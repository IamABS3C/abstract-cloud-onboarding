"""A small evaluator for compiled ARM templates, enough to compute what a deployment would PUT for its Data Collection
Rules without Azure: template expressions, variables (with copy loops), lambdas, conditions, nested module deployments
(with resource copy loops) and the functions the Sentinel templates use.

It is a test instrument, not a deployment engine. Values that only Azure knows (uniqueString, guid, the ids of the
subscription and resource group) come from the Context and are placeholders by default. A function it does not know
raises, so a template that starts using one fails the test that relies on it instead of being evaluated wrongly.

  python -m tools.templates.armeval <azuredeploy.json> <parameters.json> [name=value ...]   print every DCR's dataflows

Calibrated against the lab: tools/sentinel-solution/lanes/tests/test_families.py compares what it computes for the lab
parameters with the Data Collection Rule Azure stored (evidence 96)."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


class ArmError(Exception):
    pass


class Fail(ArmError):
    """The template's own fail(): a deployment Azure would refuse with this message."""


@dataclass
class Context:
    subscription_id: str = "00000000-0000-0000-0000-000000000000"
    tenant_id: str = "11111111-1111-1111-1111-111111111111"
    resource_group: str = "rg"
    location: str = "eastus"


# ---------------------------------------------------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------------------------------------------------
_TOKEN = re.compile(r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>-?\d+)|(?P<name>[A-Za-z_$][A-Za-z0-9_$#]*)|(?P<op>\.\?|[()\[\],.]))")


def _tokens(text):
    pos, out = 0, []
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            if text[pos:].strip() == "":
                break
            raise ArmError(f"cannot parse at {text[pos:pos + 40]!r}")
        pos = m.end()
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
    return out


class _Parser:
    def __init__(self, text):
        self.t = _tokens(text)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if value is not None and tok[1] != value:
            raise ArmError(f"expected {value!r}, got {tok[1]!r}")
        self.i += 1
        return tok

    def expr(self):
        kind, val = self.take()
        if kind == "str":
            node = ("lit", val[1:-1].replace("''", "'"))
        elif kind == "num":
            node = ("lit", int(val))
        elif kind == "name":
            self.take("(")
            args = []
            if self.peek()[1] != ")":
                args.append(self.expr())
                while self.peek()[1] == ",":
                    self.take(",")
                    args.append(self.expr())
            self.take(")")
            node = ("call", val, args)
        else:
            raise ArmError(f"unexpected {val!r}")
        while True:
            op = self.peek()[1]
            if op in (".", ".?"):
                self.take()
                node = ("prop", node, self.take()[1], op == ".?")
            elif op == "[":
                self.take("[")
                idx = self.expr()
                self.take("]")
                node = ("index", node, idx)
            else:
                return node


_CACHE = {}


def parse(text):
    if text not in _CACHE:
        p = _Parser(text)
        node = p.expr()
        if p.i != len(p.t):
            raise ArmError(f"trailing tokens in {text[:80]!r}")
        _CACHE[text] = node
    return _CACHE[text]


def is_expression(value):
    return isinstance(value, str) and value.startswith("[") and value.endswith("]") and not value.startswith("[[")


# ---------------------------------------------------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------------------------------------------------
class Scope:
    def __init__(self, template, params, ctx, deployment_name="main"):
        self.template = template
        self.ctx = ctx
        self.deployment_name = deployment_name
        self.params_given = params
        self._params = {}
        self._vars = {}
        self._var_defs = dict(template.get("variables", {}))
        self._copy_vars = {c["name"]: c for c in self._var_defs.pop("copy", [])}
        self.copy_index = {}
        self.lambda_vars = [{}]
        self.modules = {}
        self.functions = {}
        for ns in template.get("functions", []):
            for name, fn in ns.get("members", {}).items():
                self.functions[f"{ns['namespace']}.{name}".lower()] = fn

    # parameters and variables -------------------------------------------------------------------------------------
    def parameter(self, name):
        if name not in self._params:
            spec = self.template.get("parameters", {}).get(name)
            if spec is None:
                raise ArmError(f"unknown parameter {name}")
            if name in self.params_given:
                self._params[name] = self.params_given[name]
            elif "defaultValue" in spec:
                self._params[name] = self.value(spec["defaultValue"])
            else:
                raise ArmError(f"parameter {name} has no value")
        return self._params[name]

    def variable(self, name):
        if name not in self._vars:
            if name in self._copy_vars:
                c = self._copy_vars[name]
                n = self.value(c["count"])
                out = []
                for i in range(n):
                    saved = dict(self.copy_index)
                    self.copy_index[name] = i
                    out.append(self.value(c["input"]))
                    self.copy_index = saved
                self._vars[name] = out
            elif name in self._var_defs:
                self._vars[name] = self.value(self._var_defs[name])
            else:
                raise ArmError(f"unknown variable {name}")
        return self._vars[name]

    # values -------------------------------------------------------------------------------------------------------
    def value(self, v):
        if isinstance(v, str):
            if is_expression(v):
                return self.eval(parse(v[1:-1]))
            if v.startswith("[["):
                return v[1:]
            return v
        if isinstance(v, list):
            return [self.value(x) for x in v]
        if isinstance(v, dict):
            out = {}
            for k, x in v.items():
                if k == "copy" and isinstance(x, list) and all(isinstance(c, dict) and "input" in c for c in x):
                    for c in x:                       # property copy loops
                        n = self.value(c["count"])
                        items = []
                        for i in range(n):
                            saved = dict(self.copy_index)
                            self.copy_index[c["name"]] = i
                            items.append(self.value(c["input"]))
                            self.copy_index = saved
                        out[c["name"]] = items
                    continue
                out[self.value(k)] = self.value(x)
            return out
        return v

    def eval(self, node):
        kind = node[0]
        if kind == "lit":
            return node[1]
        if kind == "prop":
            base = self.eval(node[1])
            if base is None and node[3]:
                return None
            if not isinstance(base, dict):
                raise ArmError(f"property {node[2]} of {type(base).__name__}")
            if node[2] not in base:
                if node[3]:
                    return None
                raise ArmError(f"no property {node[2]}")
            return base[node[2]]
        if kind == "index":
            base, idx = self.eval(node[1]), self.eval(node[2])
            if isinstance(base, dict):
                return base[idx]
            return base[idx]
        name, args = node[1], node[2]
        fn = _LAZY.get(name.lower())
        if fn:
            return fn(self, args)
        fn = _FUNCS.get(name.lower())
        if fn:
            return fn(*[self.eval(a) for a in args])
        if name.lower() in self.functions or "." in name:
            return self.user_function(name, [self.eval(a) for a in args])
        raise ArmError(f"function {name} is not implemented")

    def user_function(self, name, args):
        fn = self.functions[name.lower()]
        inner = Scope({"parameters": {p["name"]: p for p in fn.get("parameters", [])}}, dict(zip([p["name"] for p in fn.get("parameters", [])], args)), self.ctx)
        inner.functions = self.functions
        return inner.value(fn["output"]["value"])


def _lambda_call(scope, lam, *values):
    if lam[0] != "call" or lam[1].lower() != "lambda":
        raise ArmError("expected a lambda")
    names = [scope.eval(a) for a in lam[2][:-1]]
    scope.lambda_vars.append(dict(zip(names, values)))
    try:
        return scope.eval(lam[2][-1])
    finally:
        scope.lambda_vars.pop()


def _lambda_var(scope, name):
    for frame in reversed(scope.lambda_vars):
        if name in frame:
            return frame[name]
    raise ArmError(f"unknown lambda variable {name}")


def _if(scope, args):
    return scope.eval(args[1]) if scope.eval(args[0]) else scope.eval(args[2])


def _and(scope, args):
    return all(scope.eval(a) for a in args)


def _or(scope, args):
    return any(scope.eval(a) for a in args)


def _filter(scope, args):
    return [x for x in scope.eval(args[0]) if _lambda_call(scope, args[1], x)]


def _map(scope, args):
    return [_lambda_call(scope, args[1], x) for x in scope.eval(args[0])]


def _reduce(scope, args):
    acc = scope.eval(args[1])
    for x in scope.eval(args[0]):
        acc = _lambda_call(scope, args[2], acc, x)
    return acc


def _fail(scope, args):
    raise Fail(scope.eval(args[0]))


_LAZY = {"if": _if, "and": _and, "or": _or, "filter": _filter, "map": _map, "reduce": _reduce, "fail": _fail,
         "lambdavariables": lambda s, a: _lambda_var(s, s.eval(a[0])),
         "parameters": lambda s, a: s.parameter(s.eval(a[0])),
         "variables": lambda s, a: s.variable(s.eval(a[0])),
         "copyindex": lambda s, a: _copy_index(s, a)}


def _copy_index(scope, args):
    vals = [scope.eval(a) for a in args]
    name = next((v for v in vals if isinstance(v, str)), None)
    offset = next((v for v in vals if isinstance(v, int)), 0)
    if name is None:
        if "__resource__" not in scope.copy_index:
            raise ArmError("copyIndex() outside a copy loop")
        return scope.copy_index["__resource__"] + offset
    return scope.copy_index[name] + offset


def _string(v):
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "True" if v else "False"
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, separators=(",", ":"))
    return str(v)


def _format(fmt, *args):
    def sub(m):
        return _string(args[int(m.group(1))])
    return re.sub(r"\{(\d+)\}", sub, fmt.replace("{{", "\x00").replace("}}", "\x01")).replace("\x00", "{").replace("\x01", "}")


def _concat(*args):
    if args and all(isinstance(a, list) for a in args):
        return [x for a in args for x in a]
    return "".join(_string(a) for a in args)


def _contains(container, item):
    if isinstance(container, str):
        return str(item) in container
    if isinstance(container, dict):
        return any(k.lower() == str(item).lower() for k in container)
    return item in container


def _union(*args):
    if all(isinstance(a, dict) for a in args):
        out = {}
        for a in args:
            out.update(a)
        return out
    out = []
    for a in args:
        for x in a:
            if x not in out:
                out.append(x)
    return out


def _empty(v):
    return v is None or (hasattr(v, "__len__") and len(v) == 0)


def _equals(a, b):
    return a == b


def _create_object(*args):
    return {args[i]: args[i + 1] for i in range(0, len(args), 2)}


def _resource_id(scope_):
    def f(*args):
        args = list(args)
        if "/" not in args[0] or args[0].count("/") < 1:
            raise ArmError("resourceId with a subscription or group argument is not implemented")
        rtype, names = args[0], args[1:]
        parts = rtype.split("/")
        path = parts[0] + "/" + parts[1] + "/" + names[0]
        for t, n in zip(parts[2:], names[1:]):
            path += f"/{t}/{n}"
        return f"/subscriptions/{scope_.ctx.subscription_id}/resourceGroups/{scope_.ctx.resource_group}/providers/{path}"
    return f


def _hash(*args):
    return hashlib.sha256("|".join(map(_string, args)).encode()).hexdigest()[:13]


def _guid(*args):
    h = hashlib.sha256("|".join(map(_string, args)).encode()).hexdigest()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _bool(v):
    return v if isinstance(v, bool) else str(v).lower() == "true"


_FUNCS = {
    "concat": _concat, "format": _format, "string": _string, "tolower": lambda s: s.lower(), "toupper": lambda s: s.upper(),
    "replace": lambda s, a, b: s.replace(a, b), "join": lambda arr, sep: sep.join(_string(x) for x in arr),
    "take": lambda v, n: v[:max(n, 0)], "skip": lambda v, n: v[max(n, 0):], "length": lambda v: len(v),
    "empty": _empty, "contains": _contains, "flatten": lambda v: [x for a in v for x in a], "union": _union,
    "createarray": lambda *a: list(a), "createobject": _create_object, "not": lambda v: not v,
    "equals": _equals, "greater": lambda a, b: a > b, "greaterorequals": lambda a, b: a >= b, "less": lambda a, b: a < b,
    "lessorequals": lambda a, b: a <= b, "add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
    "div": lambda a, b: a // b, "mod": lambda a, b: a % b, "min": lambda *a: min(a[0] if len(a) == 1 else a),
    "max": lambda *a: max(a[0] if len(a) == 1 else a), "substring": lambda s, i, n=None: s[i:] if n is None else s[i:i + n],
    "split": lambda s, d: s.split(d) if isinstance(d, str) else re.split("|".join(map(re.escape, d)), s),
    "startswith": lambda s, p: s.lower().startswith(p.lower()), "endswith": lambda s, p: s.lower().endswith(p.lower()),
    "indexof": lambda s, p: s.lower().find(p.lower()), "trim": lambda s: s.strip(), "first": lambda v: v[0] if v else None,
    "last": lambda v: v[-1] if v else None, "true": lambda: True, "false": lambda: False, "null": lambda: None,
    "json": lambda s: json.loads(s), "bool": _bool, "int": lambda v: int(v), "coalesce": lambda *a: next((x for x in a if x is not None), None),
    "items": lambda d: [{"key": k, "value": v} for k, v in d.items()], "objectkeys": lambda d: list(d),
    "trygetvalue": lambda d, k: (d or {}).get(k) if isinstance(d, dict) else None,
    "tryget": lambda d, k: (d or {}).get(k) if isinstance(d, dict) else None,
    # utcNow is allowed only in a parameter default (the destination script's forceUpdateTag); a fixed value keeps the
    # evaluation repeatable.
    "utcnow": lambda fmt="yyyyMMddTHHmmssZ": "20261203T000000Z",
    "uniquestring": _hash, "guid": _guid, "uri": lambda base, rel: base.rstrip("/") + "/" + rel.lstrip("/") if not base.endswith("/") else base + rel,
    "range": lambda a, n: list(range(a, a + n)),
}


def _scope_funcs(scope):
    ctx = scope.ctx
    return {
        "resourcegroup": lambda: {"id": f"/subscriptions/{ctx.subscription_id}/resourceGroups/{ctx.resource_group}",
                                  "name": ctx.resource_group, "location": ctx.location},
        "subscription": lambda: {"id": f"/subscriptions/{ctx.subscription_id}", "subscriptionId": ctx.subscription_id,
                                 "tenantId": ctx.tenant_id},
        "environment": lambda: {"name": "AzureCloud", "suffixes": {"keyvaultDns": ".vault.azure.net", "storage": "core.windows.net"},
                                "resourceManager": "https://management.azure.com/"},
        "resourceid": _resource_id(scope),
        "subscriptionresourceid": lambda t, *n: f"/subscriptions/{ctx.subscription_id}/providers/{t}/" + "/".join(n),
        "extensionresourceid": lambda base, t, *n: f"{base}/providers/{t}/" + "/".join(n),
        "deployment": lambda: {"name": scope.deployment_name},
        "reference": lambda rid, *rest: _reference(scope, rid),
    }


_orig_eval = Scope.eval


def _reference(scope, rid):
    marker = "/providers/Microsoft.Resources/deployments/"
    if marker in rid:
        name = rid.split(marker, 1)[1]
        if name in scope.modules:
            return {"outputs": scope.modules[name]()}
    raise ArmError(f"reference() to {rid} needs Azure: only a module's outputs can be evaluated here")


def _eval_with_scope_funcs(self, node):
    if node[0] == "call":
        fn = _scope_funcs(self).get(node[1].lower())
        if fn:
            return fn(*[self.eval(a) for a in node[2]])
    return _orig_eval(self, node)


Scope.eval = _eval_with_scope_funcs


# ---------------------------------------------------------------------------------------------------------------------
# Deployments
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Resource:
    path: str                 # module chain, e.g. main/abstract-sentinel-data-plane
    type: str
    name: str
    properties: dict = field(default_factory=dict)


def _resources(template):
    res = template.get("resources", [])
    return list(res.values()) if isinstance(res, dict) else list(res)


def _module_params(scope, res):
    """A module's parameter values: each is {value: x}, or an expression that yields {value: x}."""
    given = res["properties"].get("parameters", {})
    given = scope.value(given) if isinstance(given, str) else given
    out = {}
    for k, v in given.items():
        v = scope.value(v) if isinstance(v, str) else v
        if isinstance(v, dict) and "value" in v:
            out[k] = scope.value(v["value"])
        elif isinstance(v, dict) and isinstance(v.get("copy"), list):
            # A property loop (a Bicep for-expression as a module parameter): {"copy": [{"name": "value", "count", "input"}]}
            loop = next(c for c in v["copy"] if c["name"] == "value")
            items = []
            for i in range(scope.value(loop["count"])):
                scope.copy_index["value"] = i
                items.append(scope.value(loop["input"]))
            scope.copy_index.pop("value", None)
            out[k] = items
    return out


class _Outputs(dict):
    """A module's outputs, each evaluated when read, as reference(<deployment>).outputs gives them."""

    def __init__(self, template, params, ctx, name):
        super().__init__()
        self._defs, self._args = template.get("outputs", {}), (template, params, ctx, name)
        self._scope = None

    def __contains__(self, key):
        return key in self._defs

    def __getitem__(self, key):
        if self._scope is None:
            self._scope = Scope(*self._args)
        return {"value": self._scope.value(self._defs[key]["value"])}


def _looped_outputs(scope, res, name, i, loop, ctx):
    saved = dict(scope.copy_index)
    scope.copy_index["__resource__"] = scope.copy_index[loop] = i
    try:
        params = _module_params(scope, res)
    finally:
        scope.copy_index.clear()
        scope.copy_index.update(saved)
    return _Outputs(res["properties"]["template"], params, ctx, name)


def deploy(template, params, ctx=None, path="main", want=lambda r: True):
    """Every resource the deployment would create (conditions and copy loops applied), with properties evaluated for the
    resources `want` selects; nested deployments are followed."""
    ctx = ctx or Context()
    scope = Scope(template, params, ctx, path.rsplit("/", 1)[-1])
    # reference(<module>).outputs.x for a module that is not in a copy loop: its outputs, evaluated when read
    for res in _resources(template):
        if res.get("type") == "Microsoft.Resources/deployments" and "template" in res.get("properties", {}) and "copy" not in res:
            name = scope.value(res["name"])
            scope.modules[name] = (lambda r=res, n=name: _Outputs(r["properties"]["template"], _module_params(scope, r), ctx, n))
        elif res.get("type") == "Microsoft.Resources/deployments" and "template" in res.get("properties", {}):
            # a module in a copy loop: one entry per iteration, its parameters evaluated at that iteration when read
            loop = res["copy"]["name"]
            for i in range(scope.value(res["copy"]["count"])):
                scope.copy_index["__resource__"] = scope.copy_index[loop] = i
                name = scope.value(res["name"])
                scope.modules[name] = (lambda r=res, n=name, i=i, loop=loop: _looped_outputs(scope, r, n, i, loop, ctx))
            scope.copy_index.pop("__resource__", None)
            scope.copy_index.pop(loop, None)
    out = []
    for res in _resources(template):
        copy = res.get("copy")
        count = scope.value(copy["count"]) if copy else 1
        for i in range(count):
            if copy:
                scope.copy_index["__resource__"] = i
                scope.copy_index[copy["name"]] = i
            if "condition" in res and not scope.value(res["condition"]):
                continue
            name = scope.value(res["name"])
            rtype = res["type"]
            if rtype == "Microsoft.Resources/deployments" and "template" in res.get("properties", {}):
                if not _has_type(res["properties"]["template"], "Microsoft.Insights/dataCollectionRules") and not want_all(want):
                    continue                          # a module with no rule in it (content, discovery) is not evaluated
                out += deploy(res["properties"]["template"], _module_params(scope, res), ctx, f"{path}/{name}", want)
                continue
            r = Resource(path, rtype, name)
            if want(r):
                r.properties = scope.value(res.get("properties", {}))
            out.append(r)
        scope.copy_index.pop("__resource__", None)
    return out


def _has_type(template, rtype):
    """Whether the template, or a module inside it, declares a resource of this type."""
    for res in _resources(template):
        if res.get("type") == rtype:
            return True
        inner = res.get("properties", {}).get("template") if isinstance(res.get("properties"), dict) else None
        if isinstance(inner, dict) and _has_type(inner, rtype):
            return True
    return False


def want_all(want):
    return getattr(want, "all", False)


def data_collection_rules(template, params, ctx=None):
    """{rule name: properties} for every Data Collection Rule the deployment creates."""
    rules = deploy(template, params, ctx, want=lambda r: r.type == "Microsoft.Insights/dataCollectionRules")
    return {r.name: r.properties for r in rules if r.type == "Microsoft.Insights/dataCollectionRules"}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    template = json.loads(Path(argv[0]).read_text())
    params = {k: v["value"] for k, v in json.loads(Path(argv[1]).read_text())["parameters"].items()}
    for kv in argv[2:]:
        k, v = kv.split("=", 1)
        params[k] = json.loads(v)
    for name, props in data_collection_rules(template, params).items():
        print(name, len(props["dataFlows"]), "dataflows")
        for f in props["dataFlows"]:
            print(f"  {len(f['transformKql']):>6}  {f['outputStream']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
