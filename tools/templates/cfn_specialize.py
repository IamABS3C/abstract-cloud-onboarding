"""Constant-fold a CloudFormation template for fixed parameter values, and prune what that makes
unreachable.

One authored template (the generic S3 source, one SourceType parameter choosing among eight log
sources) becomes eight per-source templates without eight copies to keep in step:

    specialize(doc, {"SourceType": "WAF"})

replaces every `Ref SourceType` and `${SourceType}` with "WAF", computes what then has literal
inputs (FindInMap, Equals/Not/And/Or, Select/Split/Join, Sub with nothing left to substitute),
removes every condition that became a constant and resolves every reference to it (resource and
output `Condition`, `Fn::If`, `!Condition` inside another condition), drops the resources,
outputs, Rules and assertions that can no longer apply, and then the parameters, conditions and
mappings nothing references any more, until nothing changes.

Only what depends on a fixed parameter is touched. A node is rebuilt only when something under
it changed; everything else is returned as the very object the input held, so an unrelated
`!Ref AWS::NoValue`, a literal `!Select`, a parameter the source never used, keep exactly the
shape they had. Logical ids are never renamed and a name expression only loses the variables
that were fixed (`${NamePrefix}-${SourceType}-queue` becomes `${NamePrefix}-WAF-queue`), so a
stack updated from the generic template to its per-source one keeps every physical resource.

`load` reads CloudFormation YAML with the short-form tags turned into their long-form maps
(`!Ref X` -> {"Ref": "X"}, `!Sub s` -> {"Fn::Sub": s}); `dump` writes them back as short-form
tags, keys in the order they were read. `params._CfnLoader` cannot be used for this: it maps every
tagged node to None, which is all a parameter reader needs.
"""
from __future__ import annotations

import copy
import re
from typing import Any

import yaml

__all__ = ["load", "dump", "specialize"]

NOVALUE_REF = {"Ref": "AWS::NoValue"}
_NOVALUE = object()          # folding produced AWS::NoValue: the enclosing key or list item goes
_UNCONVERTED = ("Ref", "Condition")


# ------------------------------------------------------------------------------------------------
# YAML
# ------------------------------------------------------------------------------------------------

class _Loader(yaml.SafeLoader):
    """SafeLoader plus CloudFormation short-form tags, read into their long-form maps (the same
    mapping cfn-lint's decoder makes, except that `!GetAtt A.B` keeps its string)."""


def _construct_tag(loader: _Loader, suffix: str, node: yaml.Node) -> dict:
    key = suffix if suffix in _UNCONVERTED else f"Fn::{suffix}"
    if isinstance(node, yaml.ScalarNode):
        return {key: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {key: loader.construct_sequence(node, deep=True)}
    return {key: loader.construct_mapping(node, deep=True)}


_Loader.add_multi_constructor("!", _construct_tag)


def load(text: str) -> dict:
    return yaml.load(text, Loader=_Loader) or {}


class _Dumper(yaml.SafeDumper):
    def increase_indent(self, flow: bool = False, indentless: bool = False):
        return super().increase_indent(flow, False)     # indent list items under their key

    def choose_scalar_style(self):
        # PyYAML writes a plain scalar only when its type is implicit, so every tagged one came
        # out quoted (`!Ref 'X'`). The tag fixes the type, so plain is safe wherever the scalar's
        # characters allow it; an empty or multi-line value keeps the style PyYAML picks.
        ev = self.event
        if (isinstance(ev, yaml.ScalarEvent) and not ev.style and ev.tag and ev.tag.startswith("!")
                and not ev.tag.startswith("!!") and ev.value and "\n" not in ev.value):
            if self.analysis is None:
                self.analysis = self.analyze_scalar(ev.value)
            if (self.flow_level and self.analysis.allow_flow_plain) or (
                    not self.flow_level and self.analysis.allow_block_plain):
                return ""
        return super().choose_scalar_style()


_FLOW_WIDTH = 100


def _flat(item: Any) -> bool:
    """A list item that fits on a flow line: a scalar, or a short-form tag over a scalar."""
    if isinstance(item, dict):
        return _tag_of(item) is not None and isinstance(next(iter(item.values())), (str, int, float, bool))
    return isinstance(item, (str, int, float, bool)) and not (isinstance(item, str) and "\n" in item)


def _flow(items: list) -> bool:
    """Short lists of scalars are written [a, b] (the source's own style for operands and
    action lists); anything nested or long is written as a block."""
    if not items or not all(_flat(i) for i in items):
        return False
    width = sum(len(str(next(iter(i.values())) if isinstance(i, dict) else i)) + 8 for i in items)
    return width <= _FLOW_WIDTH


def _represent_list(dumper: _Dumper, items: list) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", items, flow_style=_flow(items))


def _tag_of(d: dict) -> str | None:
    if len(d) != 1:
        return None
    (k, v), = d.items()
    if k == "Ref" and isinstance(v, str):
        return "!Ref"
    if k == "Condition" and isinstance(v, str):
        return "!Condition"
    if isinstance(k, str) and k.startswith("Fn::") and len(k) > 4 and k not in _LONG_FORM_ONLY:
        return "!" + k[4:]
    return None


# The rule-only functions are documented with no YAML short form, so they are written long-form.
_LONG_FORM_ONLY = frozenset({"Fn::Contains", "Fn::EachMemberEquals", "Fn::EachMemberIn", "Fn::RefAll",
                             "Fn::ValueOf", "Fn::ValueOfAll"})


def _represent_str(dumper: _Dumper, s: str) -> yaml.Node:
    if "\n" in s:
        return dumper.represent_scalar("tag:yaml.org,2002:str", s, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", s)


def _represent_dict(dumper: _Dumper, d: dict) -> yaml.Node:
    tag = _tag_of(d)
    if tag is None:
        return dumper.represent_mapping("tag:yaml.org,2002:map", d.items())
    (v,) = d.values()
    if isinstance(v, str):
        node = _represent_str(dumper, v)
        node.tag = tag
        return node
    if isinstance(v, list):
        return dumper.represent_sequence(tag, v, flow_style=_flow(v))
    if isinstance(v, dict):
        return dumper.represent_mapping(tag, v.items())
    return dumper.represent_scalar(tag, str(v))


_Dumper.add_representer(dict, _represent_dict)
_Dumper.add_representer(str, _represent_str)
_Dumper.add_representer(list, _represent_list)


def dump(doc: dict) -> str:
    return yaml.dump(doc, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1 << 16,
                     default_flow_style=False)


# ------------------------------------------------------------------------------------------------
# References
# ------------------------------------------------------------------------------------------------

_SUB_VAR = re.compile(r"\$\{([^}]*)\}")
_SECTIONS_WITH_REFS = ("Conditions", "Rules", "Resources", "Outputs")
_INTERFACE = "AWS::CloudFormation::Interface"


def _sub_vars(s: str) -> list[str]:
    return [m.group(1) for m in _SUB_VAR.finditer(s) if not m.group(1).startswith("!")]


class _Refs:
    """Every name a template refers to: parameters and resources (Ref, Sub, GetAtt, DependsOn),
    conditions (Condition attributes, Fn::If, !Condition) and mappings (FindInMap)."""

    def __init__(self, doc: dict):
        self.names: set[str] = set()          # Ref/Sub targets: parameters, resources, pseudo
        self.getatt: set[str] = set()         # resources named by GetAtt or ${X.Attr}
        self.conditions: set[str] = set()
        self.mappings: set[str] = set()
        self.all_mappings = False             # a FindInMap whose map name is not a literal
        self.depends: set[str] = set()
        meta = {k: v for k, v in (doc.get("Metadata") or {}).items() if k != _INTERFACE}
        self._walk(meta)
        for sec in _SECTIONS_WITH_REFS:
            for body in (doc.get(sec) or {}).values():
                if sec in ("Resources", "Outputs") and isinstance(body, dict):
                    if isinstance(body.get("Condition"), str):
                        self.conditions.add(body["Condition"])
                    dep = body.get("DependsOn")
                    self.depends.update([dep] if isinstance(dep, str) else dep or [])
                    self._walk({k: v for k, v in body.items() if k not in ("Condition", "DependsOn")})
                else:
                    self._walk(body)

    def _walk(self, x: Any) -> None:
        if isinstance(x, list):
            for i in x:
                self._walk(i)
            return
        if not isinstance(x, dict):
            return
        if len(x) == 1:
            (k, v), = x.items()
            if k == "Ref" and isinstance(v, str):
                self.names.add(v)
                return
            if k == "Condition" and isinstance(v, str):
                self.conditions.add(v)
                return
            if k == "Fn::GetAtt":
                target = v.split(".", 1)[0] if isinstance(v, str) else v[0] if isinstance(v, list) and v else None
                if isinstance(target, str):
                    self.getatt.add(target)
                self._walk(v)
                return
            if k == "Fn::If" and isinstance(v, list) and v and isinstance(v[0], str):
                self.conditions.add(v[0])
                self._walk(v[1:])
                return
            if k == "Fn::FindInMap" and isinstance(v, list) and v:
                if isinstance(v[0], str):
                    self.mappings.add(v[0])
                else:
                    self.all_mappings = True
                self._walk(v)
                return
            if k == "Fn::Sub":
                s, local = (v, {}) if isinstance(v, str) else (v[0], v[1] if len(v) > 1 else {})
                if isinstance(s, str):
                    for name in _sub_vars(s):
                        if name in local:
                            continue
                        if "." in name and not name.startswith("AWS::"):
                            self.getatt.add(name.split(".", 1)[0])
                        else:
                            self.names.add(name)
                self._walk(local)
                return
        for v in x.values():
            self._walk(v)


# ------------------------------------------------------------------------------------------------
# Folding
# ------------------------------------------------------------------------------------------------

def _literal(x: Any) -> bool:
    return isinstance(x, (str, int, float, bool))


def _text(x: Any) -> str:
    """CloudFormation compares Fn::Equals operands as strings; YAML `true` is the string "true"."""
    if isinstance(x, bool):
        return "true" if x else "false"
    return str(x)


def _list_type(p: dict) -> bool:
    t = str(p.get("Type", "String"))
    return t == "CommaDelimitedList" or "List<" in t


class _Specializer:
    def __init__(self, doc: dict, fixed: dict[str, str]):
        self.doc = copy.deepcopy(doc)
        params = self.doc.get("Parameters") or {}
        self.fixed: dict[str, Any] = {}
        for name, value in fixed.items():
            if name not in params:
                raise ValueError(f"cannot fix {name!r}: the template has no such parameter")
            p = params[name]
            value = str(value)
            allowed = p.get("AllowedValues")
            if allowed is not None and value not in [_text(a) for a in allowed]:
                raise ValueError(f"cannot fix {name}={value!r}: not one of its AllowedValues {allowed}")
            pattern = p.get("AllowedPattern")
            if pattern is not None and not re.fullmatch(str(pattern), value):
                raise ValueError(f"cannot fix {name}={value!r}: does not match its AllowedPattern {pattern!r}")
            self.fixed[name] = value.split(",") if _list_type(p) else value
        self.consts: dict[str, bool] = {}
        self.removed: set[str] = set()

    # ---- value context ---------------------------------------------------------------------

    def v(self, x: Any) -> Any:
        """x with every fixed parameter folded; x itself when nothing under it changed."""
        if isinstance(x, list):
            out, changed = [], False
            for item in x:
                r = self.v(item)
                changed |= r is not item
                if r is not _NOVALUE:
                    out.append(r)
            return out if changed else x
        if not isinstance(x, dict):
            return x
        if len(x) == 1:
            (k, arg), = x.items()
            handler = self._handlers.get(k)
            if handler is not None:
                return handler(self, x, arg)
            if isinstance(k, str) and k.startswith("Fn::"):
                r = self.v(arg)
                if r is arg:
                    return x
                return {k: NOVALUE_REF if r is _NOVALUE else r}
        out, changed = {}, False
        for key, val in x.items():
            r = self.v(val)
            changed |= r is not val
            if r is not _NOVALUE:
                out[key] = r
        return out if changed else x

    def _args(self, arg: list) -> tuple[list, bool]:
        """Fold an intrinsic's positional arguments; a NoValue result stays a NoValue Ref."""
        out, changed = [], False
        for a in arg:
            r = self.v(a)
            changed |= r is not a
            out.append(NOVALUE_REF if r is _NOVALUE else r)
        return out, changed

    def _ref(self, x: dict, name: Any) -> Any:
        if isinstance(name, str) and name in self.fixed:
            return copy.deepcopy(self.fixed[name])
        return x

    def _if(self, x: dict, arg: Any) -> Any:
        if not (isinstance(arg, list) and len(arg) == 3 and isinstance(arg[0], str)):
            return x
        if arg[0] in self.consts:
            branch = arg[1] if self.consts[arg[0]] else arg[2]
            if branch == NOVALUE_REF:
                return _NOVALUE
            r = self.v(branch)
            return copy.deepcopy(r) if r is branch else r
        a, b = self.v(arg[1]), self.v(arg[2])
        if a is arg[1] and b is arg[2]:
            return x
        return {"Fn::If": [arg[0], NOVALUE_REF if a is _NOVALUE else a, NOVALUE_REF if b is _NOVALUE else b]}

    def _substitute(self, s: str, shadowed: set[str], inline: dict[str, str]) -> str:
        def rep(m: re.Match) -> str:
            name = m.group(1)
            if name in inline:
                value = inline[name]
            elif name in self.fixed and name not in shadowed and isinstance(self.fixed[name], str):
                value = self.fixed[name]
            else:
                return m.group(0)
            return value.replace("${", "${!")      # a literal "${" must not become a variable
        return _SUB_VAR.sub(rep, s)

    def _sub(self, x: dict, arg: Any) -> Any:
        if isinstance(arg, str):
            s = self._substitute(arg, set(), {})
            if s == arg:
                return x
            return s if "${" not in s else {"Fn::Sub": s}
        if not (isinstance(arg, list) and len(arg) == 2 and isinstance(arg[0], str) and isinstance(arg[1], dict)):
            return x
        template, local = arg
        folded = self.v(local)
        # a variable whose value just became a literal string is written into the string, the way
        # a fixed ${Param} is; a variable that was already literal in the source is left alone
        inline = {n: val for n, val in folded.items()
                  if isinstance(val, str) and (folded is not local and val is not local.get(n))}
        rest = {n: (NOVALUE_REF if val is _NOVALUE else val) for n, val in folded.items() if n not in inline}
        s = self._substitute(template, set(local), inline)
        if s == template and folded is local:
            return x
        if not rest:
            return s if "${" not in s else {"Fn::Sub": s}
        return {"Fn::Sub": [s, rest]}

    def _findinmap(self, x: dict, arg: Any) -> Any:
        if not isinstance(arg, list):
            return x
        args, changed = self._args(arg)
        if not changed:
            return x
        if len(args) == 3 and all(isinstance(a, str) for a in args):
            m, k1, k2 = args
            try:
                return copy.deepcopy(self.doc["Mappings"][m][k1][k2])
            except (KeyError, TypeError):
                raise ValueError(f"Fn::FindInMap {args} names no mapping entry") from None
        return {"Fn::FindInMap": args}

    def _select(self, x: dict, arg: Any) -> Any:
        if not (isinstance(arg, list) and len(arg) == 2):
            return x
        args, changed = self._args(arg)
        if not changed:
            return x
        i, lst = args
        if _literal(i) and not isinstance(i, bool) and isinstance(lst, list) and all(_literal(e) for e in lst):
            idx = int(i)
            if not 0 <= idx < len(lst):
                raise ValueError(f"Fn::Select index {idx} is outside {lst}")
            return lst[idx]
        return {"Fn::Select": args}

    def _split(self, x: dict, arg: Any) -> Any:
        if not (isinstance(arg, list) and len(arg) == 2):
            return x
        args, changed = self._args(arg)
        if not changed:
            return x
        d, s = args
        if isinstance(d, str) and isinstance(s, str):
            return s.split(d)
        return {"Fn::Split": args}

    def _join(self, x: dict, arg: Any) -> Any:
        if not (isinstance(arg, list) and len(arg) == 2):
            return x
        args, changed = self._args(arg)
        if not changed:
            return x
        d, lst = args
        if isinstance(d, str) and isinstance(lst, list) and all(_literal(e) for e in lst):
            return d.join(_text(e) for e in lst)
        return {"Fn::Join": args}

    _handlers = {"Ref": _ref, "Fn::If": _if, "Fn::Sub": _sub, "Fn::FindInMap": _findinmap,
                 "Fn::Select": _select, "Fn::Split": _split, "Fn::Join": _join}

    # ---- condition context -----------------------------------------------------------------

    def c(self, x: Any) -> Any:
        """A condition expression folded: True/False when it is now constant, else the expression
        (x itself when nothing under it changed)."""
        if isinstance(x, dict) and len(x) == 1:
            (k, arg), = x.items()
            if k == "Condition" and isinstance(arg, str):
                return self.consts.get(arg, x)
            if k == "Fn::Equals" and isinstance(arg, list) and len(arg) == 2:
                a, b = self.v(arg[0]), self.v(arg[1])
                if a is arg[0] and b is arg[1]:
                    return x
                if _literal(a) and _literal(b):
                    return _text(a) == _text(b)
                return {"Fn::Equals": [a, b]}
            if k == "Fn::Not" and isinstance(arg, list) and len(arg) == 1:
                r = self.c(arg[0])
                if isinstance(r, bool):
                    return not r
                return x if r is arg[0] else {"Fn::Not": [r]}
            if k in ("Fn::And", "Fn::Or") and isinstance(arg, list):
                items = [self.c(i) for i in arg]
                if all(r is i for r, i in zip(items, arg)):
                    return x
                absorbing = k == "Fn::Or"          # Or(..., true) is true; And(..., false) is false
                if any(r is absorbing for r in items):
                    return absorbing
                kept = [r for r in items if not isinstance(r, bool)]
                if not kept:
                    return not absorbing
                if len(kept) == 1:
                    return kept[0]
                return {k: kept}
        r = self.v(x)
        return NOVALUE_REF if r is _NOVALUE else r

    def _top_condition(self, body: Any) -> Any:
        """A template condition must be an Fn:: function. When one folds to a bare `!Condition Y`
        it takes Y's (current) definition instead, so it keeps its name and every reference to it
        stays as written."""
        seen = set()
        while isinstance(body, dict) and set(body) == {"Condition"} and isinstance(body["Condition"], str):
            name = body["Condition"]
            if name in seen or name not in (self.doc.get("Conditions") or {}):
                break
            seen.add(name)
            body = copy.deepcopy(self.doc["Conditions"][name])
        return body

    # ---- passes ----------------------------------------------------------------------------

    def _conditions(self) -> bool:
        conds = self.doc.get("Conditions")
        if not conds:
            return False
        changed = False
        for name, body in list(conds.items()):
            r = self.c(body)
            if isinstance(r, bool):
                self.consts[name] = r
                del conds[name]
                changed = True
                continue
            r = self._top_condition(r)
            if r is not body:
                conds[name] = r
                changed = True
        return changed

    def _rules(self) -> bool:
        rules = self.doc.get("Rules")
        if not rules:
            return False
        changed = False
        for name, rule in list(rules.items()):
            new = dict(rule)
            if "RuleCondition" in rule:
                r = self.c(rule["RuleCondition"])
                if r is False:
                    del rules[name]
                    changed = True
                    continue
                if r is True:
                    del new["RuleCondition"]
                else:
                    new["RuleCondition"] = r
            assertions = []
            for a in rule.get("Assertions") or []:
                r = self.c(a.get("Assert"))
                if r is True:
                    continue
                if r is False:
                    raise ValueError(f"Rule {name}: an assertion can never hold for {self._fixed_text()}"
                                     f" ({a.get('AssertDescription', 'no description')})")
                assertions.append(a if r is a.get("Assert") else {**a, "Assert": r})
            if not assertions:
                del rules[name]
                changed = True
                continue
            new["Assertions"] = assertions
            if new != rule:
                rules[name] = new
                changed = True
        return changed

    def _entries(self, section: str) -> bool:
        entries = self.doc.get(section)
        if not entries:
            return False
        changed = False
        for lid, body in list(entries.items()):
            if not isinstance(body, dict):
                continue
            new = body
            cond = body.get("Condition")
            if isinstance(cond, str) and cond in self.consts:
                if not self.consts[cond]:
                    del entries[lid]
                    if section == "Resources":
                        self.removed.add(lid)
                    changed = True
                    continue
                new = {k: v for k, v in body.items() if k != "Condition"}
            out = {}
            for key, val in new.items():
                if key in ("Type", "Condition"):
                    out[key] = val
                    continue
                if key == "DependsOn":
                    deps = [val] if isinstance(val, str) else val
                    kept = [d for d in deps if d not in self.removed]
                    if len(kept) == len(deps):
                        out[key] = val
                    elif kept:
                        out[key] = kept if isinstance(val, list) else kept[0]
                    continue
                r = self.v(val)
                if r is _NOVALUE:
                    if section == "Outputs" and key == "Value":
                        raise ValueError(f"output {lid}'s Value folds to AWS::NoValue")
                    continue
                out[key] = r
            if out != body or any(out[k] is not body.get(k) for k in out):
                entries[lid] = out
                changed = True
        return changed

    def _metadata(self) -> bool:
        meta = self.doc.get("Metadata")
        if not meta:
            return False
        changed = False
        for key, val in list(meta.items()):
            if key == _INTERFACE:
                continue
            r = self.v(val)
            if r is not val:
                changed = True
                if r is _NOVALUE:
                    del meta[key]
                else:
                    meta[key] = r
        return changed

    def _prune(self, before: _Refs) -> bool:
        """Remove parameters, conditions and mappings the source referenced and nothing references
        now (one the source never used is left: that is not this specialization's doing). A fixed
        parameter goes whatever: it is no longer a parameter."""
        now = _Refs(self.doc)
        changed = False
        params = self.doc.get("Parameters") or {}
        for name in list(params):
            gone = name in self.fixed or (name in before.names and name not in now.names)
            if gone:
                del params[name]
                changed = True
        conds = self.doc.get("Conditions") or {}
        for name in list(conds):
            if name in before.conditions and name not in now.conditions:
                del conds[name]
                changed = True
        maps = self.doc.get("Mappings") or {}
        if not now.all_mappings:
            for name in list(maps):
                if (name in before.mappings or before.all_mappings) and name not in now.mappings:
                    del maps[name]
                    changed = True
        return changed

    def _interface(self) -> None:
        meta = self.doc.get("Metadata") or {}
        iface = meta.get(_INTERFACE)
        if not isinstance(iface, dict):
            return
        params = self.doc.get("Parameters") or {}
        groups = iface.get("ParameterGroups")
        if isinstance(groups, list):
            new = []
            for g in groups:
                names = g.get("Parameters") or []
                kept = [n for n in names if n in params]
                if not kept and names:
                    continue
                new.append(g if len(kept) == len(names) else {**g, "Parameters": kept})
            if new != groups:
                if new:
                    iface["ParameterGroups"] = new
                else:
                    del iface["ParameterGroups"]
        labels = iface.get("ParameterLabels")
        if isinstance(labels, dict):
            kept_labels = {n: v for n, v in labels.items() if n in params}
            if kept_labels != labels:
                if kept_labels:
                    iface["ParameterLabels"] = kept_labels
                else:
                    del iface["ParameterLabels"]
        if not iface:
            del meta[_INTERFACE]

    def _check_dangling(self) -> None:
        refs = _Refs(self.doc)
        params = set(self.doc.get("Parameters") or {})
        resources = set(self.doc.get("Resources") or {})
        conds = set(self.doc.get("Conditions") or {})
        maps = set(self.doc.get("Mappings") or {})
        bad = sorted(n for n in refs.names if not n.startswith("AWS::") and n not in params | resources)
        bad += sorted(f"GetAtt {n}" for n in refs.getatt if n not in resources)
        bad += sorted(f"DependsOn {n}" for n in refs.depends if n not in resources)
        bad += sorted(f"condition {n}" for n in refs.conditions if n not in conds)
        bad += sorted(f"mapping {n}" for n in refs.mappings if n not in maps)
        if bad:
            raise ValueError(f"specializing for {self._fixed_text()} leaves references to what it removed: "
                             + ", ".join(bad))

    def _fixed_text(self) -> str:
        return ", ".join(f"{k}={v!r}" for k, v in self.fixed.items())

    def run(self) -> dict:
        if not self.fixed:
            return self.doc
        before = _Refs(self.doc)
        while True:
            changed = False
            while self._conditions():
                changed = True
            changed |= self._rules()
            changed |= self._entries("Resources")
            changed |= self._entries("Outputs")
            changed |= self._metadata()
            changed |= self._prune(before)
            if not changed:
                break
        self._interface()
        for section in ("Parameters", "Mappings", "Conditions", "Rules", "Outputs", "Metadata"):
            if section in self.doc and self.doc[section] == {}:
                del self.doc[section]
        self._check_dangling()
        return self.doc


def specialize(doc: dict, fixed: dict[str, str]) -> dict:
    """A copy of doc with each parameter in fixed replaced by its value, folded and pruned. doc is
    not modified. Raises ValueError for an unknown parameter, a value its AllowedValues or
    AllowedPattern refuses, a Rule the value can never satisfy, or a result that would still refer
    to something specializing removed."""
    return _Specializer(doc, fixed).run()
