"""Minimal evaluator for createUiDefinition expressions, enough for this form's outputs and visibility.

Values: basics/steps control values come from a dict keyed by dotted path ('basics.choice', 'app.on_app.appMode').
Unknown functions raise. Hidden controls keep their values (portal behaviour is that the value is still the default).
"""
import json, re

class Lam:
    def __init__(self, params, body): self.params, self.body = params, body

def tokenize(s):
    toks = []; i = 0
    while i < len(s):
        c = s[i]
        if c.isspace(): i += 1; continue
        if c == "'":
            j = i + 1; buf = []
            while True:
                if s[j] == "'":
                    if j + 1 < len(s) and s[j+1] == "'": buf.append("'"); j += 2; continue
                    break
                buf.append(s[j]); j += 1
            toks.append(('str', ''.join(buf))); i = j + 1; continue
        if s.startswith('=>', i): toks.append(('arrow', '=>')); i += 2; continue
        if c in '(),.[]': toks.append((c, c)); i += 1; continue
        m = re.match(r'-?\d+', s[i:])
        if m and (c.isdigit() or c == '-'): toks.append(('num', int(m.group()))); i += len(m.group()); continue
        m = re.match(r'[A-Za-z_$][A-Za-z0-9_\-]*', s[i:])
        if m: toks.append(('id', m.group())); i += len(m.group()); continue
        raise ValueError('bad char %r at %d in %s' % (c, i, s[:80]))
    return toks

class P:
    def __init__(self, toks): self.t = toks; self.i = 0
    def peek(self, k=0): return self.t[self.i+k] if self.i+k < len(self.t) else (None, None)
    def eat(self, kind=None):
        tok = self.t[self.i]
        if kind and tok[0] != kind: raise ValueError('expected %s got %s' % (kind, tok))
        self.i += 1; return tok
    def expr(self):
        # lambda: ( id ) => expr
        if self.peek()[0] == '(' and self.peek(1)[0] == 'id' and self.peek(2)[0] == ')' and self.peek(3)[0] == 'arrow':
            self.eat('('); name = self.eat('id')[1]; self.eat(')'); self.eat('arrow')
            return ('lam', [name], self.expr())
        tok = self.eat()
        if tok[0] == 'str': node = ('lit', tok[1])
        elif tok[0] == 'num': node = ('lit', tok[1])
        elif tok[0] == 'id':
            if self.peek()[0] == '(':
                self.eat('('); args = []
                if self.peek()[0] != ')':
                    args.append(self.expr())
                    while self.peek()[0] == ',': self.eat(','); args.append(self.expr())
                self.eat(')'); node = ('call', tok[1], args)
            elif tok[1] in ('true', 'false'): node = ('lit', tok[1] == 'true')
            else: node = ('var', tok[1])
        else: raise ValueError('unexpected %s' % (tok,))
        while self.peek()[0] in ('.', '['):
            if self.peek()[0] == '.':
                self.eat('.'); name = self.eat('id')[1]; node = ('prop', node, name)
            else:
                self.eat('['); idx = self.expr(); self.eat(']'); node = ('idx', node, idx)
        return node

def parse_expr(s):
    p = P(tokenize(s)); n = p.expr()
    if p.i != len(p.t): raise ValueError('trailing tokens in ' + s[:100])
    return n

def jsonish_eq(a, b):
    if isinstance(a, str) and isinstance(b, str): return a == b
    return a == b

class Ctx:
    def __init__(self, values, env):
        self.values = values; self.env = env
    def control(self, path):
        if path in self.values: return self.values[path]
        return None

def ev(n, ctx, scope):
    k = n[0]
    if k == 'lit': return n[1]
    if k == 'var':
        if n[1] in scope: return scope[n[1]]
        raise ValueError('unknown var ' + n[1])
    if k == 'lam': return Lam(n[1], n[2])
    if k == 'prop':
        if n[1][0] == 'call' and n[1][1] == 'steps':
            step = ev(n[1][2][0], ctx, scope)
            # collect path
            return ctx.control(step + '.' + n[2]) if False else _steps_prop(ctx, step, [n[2]])
        base = ev(n[1], ctx, scope)
        if isinstance(base, _StepRef): return base.sub(n[2])
        if base is None: raise NullRef('null.%s' % n[2])
        if isinstance(base, dict): return base.get(n[2])
        raise ValueError('prop %s on %r' % (n[2], type(base)))
    if k == 'idx':
        base = ev(n[1], ctx, scope); i = ev(n[2], ctx, scope)
        return base[i]
    if k == 'call':
        return call(n[1], n[2], ctx, scope)
    raise ValueError(k)

class NullRef(Exception): pass

class _StepRef:
    def __init__(self, ctx, path): self.ctx, self.path = ctx, path
    def sub(self, name):
        p = self.path + '.' + name
        if p in self.ctx.values:
            v = self.ctx.values[p]
            return v
        # maybe deeper
        if any(key.startswith(p + '.') for key in self.ctx.values): return _StepRef(self.ctx, p)
        return None

def _steps_prop(ctx, step, names):
    return _StepRef(ctx, step).sub(names[0])

def truthy(v): return bool(v)

def call(name, args, ctx, scope):
    E = lambda a: ev(a, ctx, scope)
    if name == 'basics':
        p = 'basics.' + E(args[0])
        v = ctx.values.get(p)
        if v is None and any(k.startswith(p + '.') for k in ctx.values): return _StepRef(ctx, p)
        return v
    if name == 'steps': return _StepRef(ctx, E(args[0]))
    if name == 'if':
        c = E(args[0]); return E(args[1]) if c else E(args[2])
    if name == 'and': return all(truthy(E(a)) for a in args)
    if name == 'or': return any(truthy(E(a)) for a in args)
    if name == 'not': return not truthy(E(args[0]))
    if name == 'equals': return E(args[0]) == E(args[1])
    if name == 'greater': return E(args[0]) > E(args[1])
    if name == 'coalesce':
        for a in args:
            v = E(a)
            if isinstance(v, _StepRef): v = None
            if v is not None: return v
        return None
    if name == 'empty':
        v = E(args[0])
        return v is None or (hasattr(v, '__len__') and len(v) == 0)
    if name == 'parse': return json.loads(E(args[0]))
    if name == 'string':
        v = E(args[0])
        if isinstance(v, str): return v
        if isinstance(v, bool): return 'true' if v else 'false'
        return json.dumps(v, separators=(',', ':'))
    if name == 'bool':
        v = E(args[0]); return v if isinstance(v, bool) else str(v).lower() == 'true'
    if name == 'concat':
        vs = [E(a) for a in args]
        if vs and isinstance(vs[0], list): return sum(vs, [])
        return ''.join('' if v is None else (v if isinstance(v, str) else json.dumps(v)) for v in vs)
    if name == 'length':
        v = E(args[0]); return 0 if v is None else len(v)
    if name == 'first':
        v = E(args[0]); return v[0] if v else None
    if name == 'filter':
        arr = E(args[0]); lam = E(args[1])
        return [x for x in (arr or []) if truthy(ev(lam.body, ctx, {**scope, lam.params[0]: x}))]
    if name == 'map':
        arr = E(args[0]); lam = E(args[1])
        return [ev(lam.body, ctx, {**scope, lam.params[0]: x}) for x in (arr or [])]
    if name == 'contains':
        c = E(args[0]); x = E(args[1])
        if c is None: raise NullRef('contains(null)')
        if isinstance(c, dict): return x in c
        return x in c
    if name == 'substring':
        s = E(args[0]); st = E(args[1]); ln = E(args[2]) if len(args) > 2 else None
        return s[st:] if ln is None else s[st:st+ln]
    if name == 'sub': return E(args[0]) - E(args[1])
    if name == 'add': return E(args[0]) + E(args[1])
    if name == 'split': return E(args[0]).split(E(args[1]))
    if name == 'replace': return E(args[0]).replace(E(args[1]), E(args[2]))
    if name == 'toLower': v = E(args[0]); return v.lower()
    if name == 'startsWith': return (E(args[0]) or '').startswith(E(args[1]))
    if name == 'location': return ctx.env['location']
    if name == 'subscription': return {'subscriptionId': ctx.env['sub']}
    if name == 'resourceGroup': return {'name': ctx.env['rg'], 'location': ctx.env['location']}
    raise ValueError('unknown fn ' + name)

def evaluate(expr, values, env):
    if not (isinstance(expr, str) and expr.startswith('[') and expr.endswith(']')):
        return expr
    n = parse_expr(expr[1:-1])
    v = ev(n, Ctx(values, env), {})
    if isinstance(v, _StepRef): v = None
    return v


# ---------------------------------------------------------------------------------------------------------------
# What the form lets through: a combination is BLOCKED when Create stays disabled, which happens when a control the
# user can see (its own `visible` and every enclosing Section's) is required and empty, or holds a value its regex or
# an isValid rule refuses. Conservative on the one undocumented point: an EMPTY, non-required TextBox is treated as
# passing (Microsoft Learn does not say its validations run), so a rule must be `required` to count as blocking.
# ---------------------------------------------------------------------------------------------------------------
def _vis(el, values, env):
    v = el.get("visible", True)
    return bool(evaluate(v, values, env)) if isinstance(v, str) else bool(v)


def _path_value(values, path):
    return values.get(path)


def visible_controls(form, values, env):
    """(path, element) for every control the user can see, Sections expanded."""
    p = form["parameters"]
    out = []

    def walk(els, prefix, shown):
        for e in els:
            path = f"{prefix}.{e['name']}"
            vis = shown and _vis(e, values, env)
            if e["type"] == "Microsoft.Common.Section":
                walk(e.get("elements", []), path, vis)
            elif vis:
                out.append((path, e))
    walk(p["basics"], "basics", True)
    for st in p["steps"]:
        walk(st["elements"], st["name"], True)
    return out


def blocks(form, values, env):
    """The reasons Create stays disabled for these values (empty list: the form lets them through)."""
    why = []
    for path, e in visible_controls(form, values, env):
        t = e["type"]
        c = e.get("constraints") or {}
        req = c.get("required", False)
        req = bool(evaluate(req, values, env)) if isinstance(req, str) else bool(req)
        v = values.get(path)
        if t in ("Microsoft.Common.TextBox", "Microsoft.Common.PasswordBox"):
            v = v or ""
            if req and v == "":
                why.append(f"{path}: required and empty")
                continue
            if v == "":
                continue
            rx = c.get("regex")
            if rx and not re.search(rx, v):
                why.append(f"{path}: regex")
            for val in c.get("validations", []):
                if "regex" in val and not re.search(val["regex"], v):
                    why.append(f"{path}: {val['message'][:60]}")
                if "isValid" in val and not evaluate(val["isValid"], values, env):
                    why.append(f"{path}: {val['message'][:60]}")
        elif t == "Microsoft.Common.DropDown":
            if req and (v is None or (e.get("multiselect") and isinstance(v, list) and not v)):
                why.append(f"{path}: required and nothing selected")
    return why
