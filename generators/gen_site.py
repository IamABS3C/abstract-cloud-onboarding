#!/usr/bin/env python3
"""Build the Abstract Cloud Onboarding console.

One self-contained HTML app. Every template is inlined so it can be read, copied
and parameterised without leaving the page.

Two constraints shaped this and are surfaced honestly in the UI rather than faked:

  * The artifact sandbox BLOCKS page-initiated downloads -- blob: and data: hrefs
    and script-driven saves are all inert. So "download" links to GitHub raw, and
    copy-to-clipboard does the real work.
  * Azure and AWS brand marks are trademark-restricted and were removed from the
    open icon sets, so the icons are a drawn concept set. Vendor identity is
    carried by the accent colours instead.

    python3 generators/gen_site.py     # -> dist/cloud-onboarding.html
"""
import json
import re

import yaml
import pathlib
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import site_data as D  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
A = json.loads((ROOT / "generators/_assets.json").read_text())
FILES, DIAG, MARK = A["files"], A["diagrams"], A["mark"]

AZ_RAW = "https://raw.githubusercontent.com/IamABS3C/abstract-azure-templates/main/"
AZ_GH = "https://github.com/IamABS3C/abstract-azure-templates/blob/main/"
GCP_GH = "https://github.com/IamABS3C/abstract-gcp-templates/blob/main/"
AWS_GH = "https://github.com/IamABS3C/abstract-aws-templates/blob/main/"
PLAIN = "https://portal.azure.com/#create/Microsoft.Template/uri/"
BRANDED = "https://portal.azure.com/#blade/Microsoft_Azure_CreateUIDef/CustomDeploymentBlade/uri/"
SHELL = ("https://shell.cloud.google.com/cloudshell/editor"
         "?cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates"
         "&cloudshell_workspace=deployments/")

_ENT = {"—": "&mdash;", "–": "&ndash;", "…": "&hellip;", "·": "&middot;",
        "→": "&rarr;", "‘": "&lsquo;", "’": "&rsquo;", "“": "&ldquo;",
        "”": "&rdquo;", "×": "&times;", "▶": "&#9654;", " ": "&nbsp;"}


def ent(t):
    for k, v in _ENT.items():
        t = t.replace(k, v)
    return t


def esc(t):
    """Text taken from templates or site data, made safe for element text and quoted
    attributes. ent() alone is not enough: a description holding <acct> or a command
    holding a double quote would otherwise break the markup around it. Entities the
    site data already spells out (&mdash;) are kept, not escaped a second time."""
    t = re.sub(r"&(?![A-Za-z]+;|#[0-9]+;)", "&amp;", str(t))
    return ent(t.replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def repo_path(k):
    """Master keys are prefixed by cloud; the published per-cloud repos are FLATTENED.
    A command quoting the master path would fail against the repo a customer clones."""
    for pre in ("gcp/terraform/", "azure/", "aws/", "gcp/"):
        if k.startswith(pre):
            return k[len(pre):]
    return k


def HAS_README(gid):
    """Three deployments ship a TUTORIAL but no README. Linking one that does not
    exist is a 404 in a customer's face, so the route is emitted only when the file
    is really there."""
    return (ROOT / "templates/gcp/terraform/deployments" / gid / "README.md").exists()


def q(u):
    return urllib.parse.quote(u, safe="")


def az_files(stem):
    out = {}
    for k in FILES:
        n = k.rsplit("/", 1)[-1]
        for suf, kind in ((".createUiDefinition.json", "ui"), (".uiFormDefinition.json", "ui"),
                          (".azuredeploy.json", "arm"), (".bicep", "bicep")):
            if n == stem + suf:
                out[kind] = k
    return out


def arm_params(path):
    if not path or path not in FILES:
        return []
    try:
        d = json.loads(FILES[path])
    except Exception:
        return []
    out = []
    for name, spec in (d.get("parameters") or {}).items():
        desc, hint = split_hint((spec.get("metadata") or {}).get("description") or "")
        out.append({"name": name, "type": spec.get("type", "string"),
                    "required": "defaultValue" not in spec,
                    "default": spec.get("defaultValue", ""),
                    "allowed": spec.get("allowedValues"),
                    "hint": hint,
                    "desc": desc})
    out.sort(key=lambda p: (not p["required"], p["name"]))
    return out


TF_VAR = re.compile(r'variable\s+"([^"]+)"\s*\{')


def _tf_blocks(text):
    """Yield (name, body) for each variable block, brace-matched so a nested
    object({...}) default does not truncate the block."""
    for m in TF_VAR.finditer(text):
        i = text.index("{", m.start())
        depth, j = 0, i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        yield m.group(1), text[i + 1:j]


def _tf_str(body, key):
    m = re.search(key + r'\s*=\s*"((?:[^"\\]|\\.)*)"', body, re.S)
    return m.group(1).replace('\\"', '"') if m else ""


def tf_params(root):
    """Parse a Terraform deployment root's variables.tf into the SAME shape
    arm_params() produces, so both feed one .pform renderer.

    The discovery hint is pulled out of the description rather than held in the
    generator: `variables.tf` is the source of truth a customer running terraform
    locally also reads, so the two can never drift."""
    key = "gcp/terraform/deployments/" + root + "/variables.tf"
    if key not in FILES:
        return []
    out = []
    for name, body in _tf_blocks(FILES[key]):
        desc, hint = split_hint(_tf_str(body, "description"))
        tm = re.search(r'\btype\s*=\s*([a-z]+)', body)
        out.append({"name": name,
                    "type": (tm.group(1) if tm else "string"),
                    "required": not re.search(r'^\s*default\s*=', body, re.M),
                    "default": "",
                    "allowed": None,
                    "hint": hint,
                    # Not truncated. These descriptions carry the reason a value matters
                    # ("not a workload project, because Pub/Sub quota is consumed here"),
                    # which is the whole point of showing them; a 200-char cut removed the
                    # clause that explained the consequence.
                    "desc": desc})
    out.sort(key=lambda p: (not p["required"], p["name"]))
    return out


def split_hint(desc):
    """Separate the discovery command from the prose around it.

    Subtle: a command CONTAINS full stops (`--query [].id`, `logGroups[].logGroupName`),
    so a pattern that stops at the first '.' silently finds nothing. A sentence boundary
    is a full stop followed by whitespace and a capital; a command's dots are not. That
    distinction is the whole rule."""
    m = re.search(r'[Ff]ind it with:\s*(.+?)(?:\.\s+(?=[A-Z])|\s*$)', desc, re.S)
    if not m:
        return desc.strip(), ""
    hint = " ".join(m.group(1).split())
    rest = (desc[:m.start()] + " " + desc[m.end():]).strip()
    return " ".join(rest.split()), hint


def param_form(pid, params, tabs, note, limit=12):
    """One field renderer for both clouds. Azure params come from the ARM template,
    GCP params from variables.tf — different sources, identical form, so a reader
    who has filled one already knows how to fill the other.

    `hint` is the discovery command. It is the difference between a form that asks
    for an organization ID and a form that tells you how to obtain one."""
    req = [x for x in params if x["required"]][:limit]
    if not req:
        return ""
    rows = ""
    for x in req:
        if x.get("allowed"):
            field = ('<select data-p="' + x["name"] + '">'
                     + "".join("<option>" + esc(str(a)) + "</option>" for a in x["allowed"])
                     + '</select>')
        else:
            dv = x["default"] if isinstance(x.get("default"), str) else ""
            field = ('<input data-p="' + x["name"] + '" placeholder="'
                     + esc(x["type"]) + '" value="' + esc(dv) + '" autocomplete="off" '
                     'spellcheck="false">')
        hint = ""
        if x.get("hint"):
            hint = ('<span class="pfh"><span class="pfhl">find it</span>'
                    '<code>' + esc(x["hint"]) + '</code>'
                    '<button class="pfhc" data-cmd="' + esc(x["hint"]) + '" '
                    'title="Copy this command">copy</button></span>')
        rows += ('<label class="pf"><span class="pfn">' + esc(x["name"]) + ' <i>required</i></span>'
                 '<span class="pfd">' + esc(x["desc"] or x["type"]) + '</span>'
                 + field + hint + '</label>')
    btns = ""
    for i, (lbl, mode) in enumerate(tabs):
        sel = ' aria-selected="true"' if i == 0 else ""
        btns += ('<button class="ptab" data-t="' + pid + '" data-m="' + mode + '"' + sel + '>'
                 + esc(lbl) + '</button>')
    return sub("Fill in your values", "grid",
               '<p class="fine">' + note + '</p>'
               '<div class="pform" data-t="' + pid + '">' + rows + '</div>'
               '<div class="pout"><div class="vbar"><div class="vtabs">' + btns + '</div>'
               '<div class="vacts"><button class="vbtn" data-act="pcopy" data-t="' + pid
               + '">Copy</button></div></div>'
               '<pre class="vbody"><code id="po-' + pid + '"></code></pre></div>')


def gcp_setup(t):
    ps = tf_params(t["id"])
    if not ps:
        return ""
    n_req = len([x for x in ps if x["required"]])
    note = (str(n_req) + ' required of ' + str(len(ps)) + ' variables. Every value you type below '
            'is substituted into the file and the command live &mdash; nothing here is a placeholder '
            'you have to remember to replace.')
    # No "gcloud equivalent" tab: these roots create sinks, IAM bindings, topics and
    # subscriptions together, and hand-writing that as gcloud for every root would be
    # invented rather than derived. The Cloud Shell sequence is the real second path.
    return param_form(t["id"], ps, [("terraform.tfvars", "tfvars"),
                                    ("terraform command", "tfcmd"),
                                    ("Cloud Shell", "shell")], note)


NAMEOF = {}


def _label(cloud, pid, fallback):
    return NAMEOF.get((cloud, pid), fallback)


def cloud_cards():
    """Step 1. The whole viewport, one question. No rail, no statistics, and
    nothing belonging to a cloud the reader has not chosen."""
    cards = ""
    for c in D.CLOUDS:
        cls = "ccard" + ("" if c["ready"] else " ccard-soon")
        act = ('data-go="c-' + c["id"] + '"' if c["ready"] else 'data-soon="1"')
        badge = ('<span class="cbadge">' + esc(c["count"]) + '</span>' if c["ready"]
                 else '<span class="cbadge cbadge-soon">' + esc(c.get("soon_label", "not built yet")) + '</span>')
        cards += ('<button class="' + cls + '" ' + act + ' data-accent="' + c["accent"] + '">'
                  '<span class="cchip">' + icon(c["icon"], "ic-b") + '</span>'
                  '<span class="cname">' + esc(c["name"]) + '</span>'
                  '<span class="ctag">' + esc(c["tagline"]) + '</span>'
                  '<span class="cwhat">' + esc(c["what"]) + '</span>'
                  '<span class="cfoot">' + badge
                  + '<span class="cfuture">' + esc(c["future"]) + '</span></span>'
                  '</button>')
    return ('<section class="panel start" id="p-start">'
            '<div class="starthead">'
            '<p class="ptag mono">Abstract Security &middot; Field Engineering</p>'
            '<h1>Which cloud are you onboarding?</h1>'
            '<p class="startsub">Pick one and everything else disappears. You will be asked how '
            'much you want to cover, then handed the template with your own values already '
            'filled in.</p></div>'
            '<div class="cgrid">' + cards + '</div>'
            '<p class="fine startfoot">Every template here is deployed from a public repository, '
            'and each one carries how well it is evidenced &mdash; run against a real account, '
            'planned against real credentials, or only compiled locally.</p>'
            '</section>')


def journey_html(cloud):
    """Step 2. Narrowing inside one cloud, in the order the decisions actually
    have to be made: where does it live, how much does it cover, what else."""
    meta = [c for c in D.CLOUDS if c["id"] == cloud][0]
    steps = D.JOURNEY.get(cloud, [])
    blocks = ""
    for n, st in enumerate(steps, 1):
        head = ('<div class="jhead"><span class="jnum">' + str(n) + '</span>'
                '<div><h3>' + esc(st["title"]) + '</h3>'
                '<p class="jnote">' + esc(st.get("note", "")) + '</p></div></div>')
        if st["kind"] == "gate":
            yes_l, yes_n = st["yes"]
            no_l, no_target = st["no"]
            body = ('<p class="jq">' + esc(st["q"]) + '</p>'
                    '<div class="jgate">'
                    '<button class="gopt gopt-yes" data-gate="yes">'
                    '<span class="goptl">' + esc(yes_l) + '</span>'
                    '<span class="goptn">' + esc(yes_n) + '</span></button>'
                    '<button class="gopt" data-go="' + no_target + '">'
                    '<span class="goptl">' + esc(no_l) + '</span>'
                    '<span class="goptn">Creates the project, links billing and enables the APIs '
                    'before anything else runs.</span></button></div>')
        else:
            items = ""
            for pid, lbl, note in st["items"]:
                items += ('<button class="jcard" data-go="' + pid + '">'
                          '<span class="jcl">' + esc(lbl) + '</span>'
                          '<span class="jcn">' + esc(note) + '</span>'
                          '<span class="jcp mono">' + esc(_label(cloud, pid, pid)) + '</span>'
                          '</button>')
            body = '<div class="jgrid">' + items + '</div>'
        blocks += '<div class="jstep">' + head + body + '</div>'
    return ('<section class="panel journey" id="p-c-' + cloud + '" data-cloud="' + cloud + '" hidden>'
            '<div class="jtop">'
            '<button class="crumb" data-go="start">&larr; All clouds</button>'
            '<h2>' + esc(meta["name"]) + '</h2>'
            '<p class="ptagline">' + esc(meta["tagline"]) + '</p></div>'
            + blocks + '</section>')


class _CfnLoader(yaml.SafeLoader):
    """CloudFormation YAML uses short-form intrinsics (!Ref, !Sub, !GetAtt).
    SafeLoader raises on them, so map every unknown ! tag to a plain value.
    We only read Parameters, so the intrinsic's semantics do not matter here."""


def _any_tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_mapping(node)


_CfnLoader.add_multi_constructor("!", _any_tag)
_CfnLoader.add_multi_constructor("tag:yaml.org,2002:", yaml.SafeLoader.construct_undefined) \
    if False else None


def cfn_params(key):
    """Parse a CloudFormation template's Parameters into the shared form shape.

    'Required' here means the reader must supply it: no Default, or a Default of ""
    which CloudFormation accepts but which the stack cannot actually run with."""
    if key not in FILES:
        return []
    try:
        doc = yaml.load(FILES[key], Loader=_CfnLoader)
    except Exception:
        return []
    out = []
    for name, spec in ((doc or {}).get("Parameters") or {}).items():
        if not isinstance(spec, dict):
            continue
        desc, hint = split_hint(str(spec.get("Description", "") or ""))
        dflt = spec.get("Default", None)
        out.append({"name": name,
                    "type": str(spec.get("Type", "String")),
                    "required": dflt is None or dflt == "",
                    "default": "" if dflt in (None, "") else str(dflt),
                    "allowed": spec.get("AllowedValues"),
                    "hint": hint,
                    "desc": desc})
    out.sort(key=lambda x: (not x["required"], x["name"]))
    return out


def aws_setup(t):
    ps = cfn_params("aws/" + t["file"])
    if not ps:
        return ""
    n = len([x for x in ps if x["required"]])
    note = (str(n) + ' required of ' + str(len(ps)) + ' parameters. Fill these in and the '
            'parameter file and the deploy command below fill in with you.')
    return param_form(t["id"], ps, [("parameters.json", "cfnjson"),
                                    ("aws cloudformation deploy", "cfncli")], note)


def icon(name, cls="ic"):
    p = D.ICONS.get(name, D.ICONS["grid"])
    return ('<svg class="' + cls + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' + p + '</svg>')


def route(label, href, kind, note=""):
    n = '<span class="rnote">' + note + '</span>' if note else ""
    return ('<a class="route route-' + kind + '" href="' + href + '" target="_blank" '
            'rel="noopener"><span class="rlabel">' + label + '</span>' + n + '</a>')


def viewer(tabs, vid):
    if not tabs:
        return ""
    btns = ""
    for i, (lbl, k) in enumerate(tabs):
        sel = ' aria-selected="true"' if i == 0 else ""
        btns += ('<button class="vtab" data-v="' + vid + '" data-f="' + k + '"' + sel + '>'
                 + lbl + '</button>')
    return ('<div class="viewer" id="v-' + vid + '" data-file="' + tabs[0][1] + '">'
            '<div class="vbar"><div class="vtabs">' + btns + '</div>'
            '<div class="vacts">'
            '<button class="vbtn" data-act="copy" data-v="' + vid + '">Copy</button>'
            '<a class="vbtn" data-act="raw" data-v="' + vid + '" href="#" target="_blank" '
            'rel="noopener">Open raw</a></div></div>'
            '<pre class="vbody"><code></code></pre></div>')


def sub(title, ic, body):
    return ('<div class="sub"><h4>' + icon(ic, "ic-h") + title + '</h4>' + body + '</div>')


CLI = {"resource-group": "az deployment group create -g &lt;rg&gt;",
       "subscription": "az deployment sub create -l &lt;region&gt;",
       "management-group": "az deployment mg create -m &lt;mg-id&gt; -l &lt;region&gt;",
       "tenant": "az deployment tenant create -l &lt;region&gt;"}


def az_panel(t):
    f = az_files(t["stem"])
    arm, bicep, ui = f.get("arm"), f.get("bicep"), f.get("ui")
    scope_name, who = D.SCOPES[t["scope"]]

    routes = []
    if t["branded"] and ui and arm:
        routes.append(route("Deploy with branded wizard",
                            BRANDED + q(AZ_RAW + repo_path(arm)) + "/createUIDefinitionUri/" + q(AZ_RAW + repo_path(ui)),
                            "primary", "Abstract's multi-step portal wizard"))
        routes.append(route("Plain portal deploy", PLAIN + q(AZ_RAW + repo_path(arm)), "ghost",
                            "Portal-generated parameter pane"))
    elif arm:
        routes.append(route("Deploy to Azure", PLAIN + q(AZ_RAW + repo_path(arm)), "primary",
                            "Portal-generated parameter pane"))
    routes.append(route("Azure Cloud Shell", "https://shell.azure.com", "ghost",
                        "az already signed in — commands below"))
    for lbl, p in t.get("scripts", []):
        routes.append(route(lbl + " script", AZ_GH + repo_path(p), "ghost", p.rsplit("/", 1)[-1]))

    tabs = []
    if bicep:
        tabs.append(("Bicep", bicep))
    if arm:
        tabs.append(("ARM JSON", arm))
    if ui:
        tabs.append(("UI definition", ui))
    for p in t.get("params", []):
        k = "azure/parameters/" + p + ".parameters.json"
        if k in FILES:
            tabs.append((p.split(".")[0], k))

    builder = ""
    ps = arm_params(arm)
    n_req = len([x for x in ps if x["required"]])
    builder = param_form(
        t["id"], ps,
        [("parameters.json", "json"), ("az command", "cli")],
        str(n_req) + ' required of ' + str(len(ps)) + ' parameters. Fill these in, then copy '
        'the parameters file or the ready-to-run command &mdash; both fill in as you type.'
    ) if ps else ""

    diagram = ""
    if t.get("diagram") and t["diagram"] in DIAG:
        diagram = sub("Architecture", "flow",
                      '<img class="diagram" loading="lazy" src="' + DIAG[t["diagram"]]
                      + '" alt="Architecture for ' + t["name"] + '">')

    warn = ""
    if not t["branded"]:
        warn = ('<p class="fine warn">This one ships a <code>uiFormDefinition</code> — a '
                '<strong>template-spec</strong> schema, which a portal deploy button does not render. '
                'The portal builds the pane from the template\'s own parameter descriptions instead.</p>')

    tf = bicep or arm or ""
    return ('<section class="panel" id="p-' + t["id"] + '" data-cloud="azure" hidden>'
            '<div class="phead"><div class="phicon">' + icon(t["icon"], "ic-b") + '</div>'
            '<p class="ptag mono">Azure · ' + scope_name + '</p><h2>' + t["name"] + '</h2>'
            '<p class="ptagline">' + t["tagline"] + '</p>'
            '<p class="pblurb">' + t["blurb"] + '</p>'
            '<p class="pwho"><b>Needs</b> ' + who + '</p></div>'
            + sub("Deploy", "hub", '<div class="routes">' + "".join(routes) + '</div>' + warn)
            + sub("Templates", "doc",
                  '<p class="fine">Read it here, copy it, or open the raw file. Downloads are blocked '
                  'inside this viewer, so <strong>Copy</strong> is the fast path.</p>' + viewer(tabs, t["id"]))
            + builder
            + sub("Command line", "shell",
                  '<pre class="vbody"><code>' + CLI[t["scope"]] + ' \\\n  --template-file ' + repo_path(tf)
                  + '</code></pre><p class="fine">Swap <code>create</code> for <code>what-if</code> to '
                    'preview. In Cloud Shell nothing needs installing:</p>'
                    '<pre class="vbody"><code>git clone https://github.com/IamABS3C/abstract-azure-templates\n'
                    'cd abstract-azure-templates\n' + CLI[t["scope"]] + ' --template-file ' + repo_path(tf)
                  + '</code></pre>')
            + diagram + '</section>')


def gcp_panel(t):
    gid = t["id"]
    tabs = [(k.rsplit("/", 1)[-1], k) for k in sorted(FILES)
            if k.startswith("gcp/terraform/deployments/" + gid + "/")][:6]
    diagram = ""
    if t.get("diagram") and t["diagram"] in DIAG:
        diagram = sub("Architecture", "flow",
                      '<img class="diagram" loading="lazy" src="' + DIAG[t["diagram"]]
                      + '" alt="Architecture for ' + t["name"] + '">')
    tag = '<span class="ptagpill">' + t["tag"] + '</span>' if t.get("tag") else ""
    tfview = sub("Terraform", "doc", viewer(tabs, gid)) if tabs else ""
    return ('<section class="panel" id="p-' + gid + '" data-cloud="gcp" hidden>'
            '<div class="phead"><div class="phicon">' + icon(t["icon"], "ic-b") + '</div>'
            '<p class="ptag mono">Google Cloud · deployment ' + gid.split("-")[0] + '</p>'
            '<h2>' + t["name"] + tag + '</h2>'
            '<p class="ptagline">' + t["tagline"] + '</p>'
            '<p class="pblurb">' + t["blurb"] + '</p></div>'
            + sub("Deploy", "shell", '<div class="routes">'
                  + route("Open in Cloud Shell", SHELL + gid + "&cloudshell_tutorial=TUTORIAL.md",
                          "primary", "Real terminal, signed in as you, tutorial beside it")
                  + route("Tutorial", GCP_GH + "deployments/" + gid + "/TUTORIAL.md", "ghost",
                          "Read it first")
                  + (route("README", GCP_GH + "deployments/" + gid + "/README.md", "ghost",
                            "Variables and outputs") if HAS_README(gid) else "") + '</div>')
            + gcp_setup(t)
            + tfview
            + sub("Run it another way", "grid",
                  '<p class="fine"><strong>Terraform, locally</strong></p>'
                  '<pre class="vbody"><code>cd deployments/' + gid + '\n'
                  'cp terraform.tfvars.example terraform.tfvars   # edit it\n'
                  'terraform init &amp;&amp; terraform plan</code></pre>'
                  '<p class="fine warn"><strong>Infrastructure Manager.</strong> There is no one-click '
                  'button — GCP has no portal-deploy equivalent. It runs Terraform on Cloud Build, so '
                  'it <strong>requires an open billing account</strong>, which the Cloud Shell path does '
                  'not.</p><pre class="vbody"><code>gcloud infra-manager previews create \\\n'
                  '  "projects/$LOG_PROJECT/locations/$LOCATION/previews/abstract-preview" \\\n'
                  '  --service-account="projects/$LOG_PROJECT/serviceAccounts/$SA_EMAIL" \\\n'
                  '  --local-source="./deployments/' + gid + '"\n\n'
                  'gcloud infra-manager deployments apply \\\n'
                  '  "projects/$LOG_PROJECT/locations/$LOCATION/deployments/abstract-log-export" \\\n'
                  '  --service-account="projects/$LOG_PROJECT/serviceAccounts/$SA_EMAIL" \\\n'
                  '  --local-source="./deployments/' + gid + '"</code></pre>'
                  '<p class="fine">The preview is <code>terraform plan</code>. Read it before applying.</p>'
                  '<p class="fine"><strong>One guided command.</strong> '
                  '<code>scripts/deploy-abstract-gcp.sh</code> is dry-run by default and prints each step '
                  'before taking it — nothing is created until <code>--confirm</code>.</p>')
            + diagram + '</section>')


def aws_panel(t):
    k = "aws/" + t["file"]
    tabs = [("CloudFormation", k)] if k in FILES else []
    tag = '<span class="ptagpill">' + t["tag"] + '</span>' if t.get("tag") else ""
    view = sub("Template", "doc", viewer(tabs, t["id"])) if tabs else ""
    return ('<section class="panel" id="p-' + t["id"] + '" data-cloud="aws" hidden>'
            '<div class="phead"><div class="phicon">' + icon(t["icon"], "ic-b") + '</div>'
            '<p class="ptag mono">AWS</p><h2>' + t["name"] + tag + '</h2>'
            '<p class="ptagline">' + t["tagline"] + '</p>'
            '<p class="pblurb">' + t["blurb"] + '</p></div>'
            + sub("Deploy", "hub", '<div class="routes">'
                  + route("Open on GitHub", AWS_GH + t["file"], "primary", t["file"].rsplit("/", 1)[-1])
                  + route("Deployment guide", AWS_GH + "docs/DEPLOYMENT.md", "ghost", "Four methods")
                  + route("Discover first", AWS_GH + "scripts/discover.sh", "ghost",
                          "Inventory the account") + '</div>')
            + aws_setup(t)
            + view
            + sub("Command line", "shell",
                  '<pre class="vbody"><code>aws cloudformation deploy \\\n'
                  '  --template-file ' + t["file"] + ' \\\n'
                  '  --stack-name abstract-&lt;source&gt; \\\n'
                  '  --capabilities CAPABILITY_NAMED_IAM \\\n'
                  '  --parameter-overrides AbstractPrincipalArn=&lt;arn&gt; ExternalId=&lt;id&gt;'
                  '</code></pre>')
            + '</section>')


def nav(items, cloud, meta):
    out = ""
    for i in items:
        m = meta(i)
        out += ('<li><button class="nitem" data-p="' + i["id"] + '" data-cloud="' + cloud
                + '" data-t="' + (i["name"] + " " + m).lower() + '">' + icon(i["icon"], "ic-n")
                + '<span class="nx"><span class="nlabel">' + i["name"] + '</span>'
                  '<span class="nmeta">' + m + '</span></span></button></li>')
    return out


# Labels used on the journey cards, so a card always names the panel it opens.
for _t in D.AZURE:
    NAMEOF[("azure", _t["id"])] = _t["name"]
for _t in D.GCP:
    NAMEOF[("gcp", _t["id"])] = _t["id"] + " \u00b7 " + _t["name"]
for _t in D.AWS:
    NAMEOF[("aws", _t["id"])] = _t["name"]

az_nav = nav(D.AZURE, "azure", lambda i: D.SCOPES[i["scope"]][0])
gcp_nav = nav(D.GCP, "gcp", lambda i: i["id"].split("-")[0])
aws_nav = nav(D.AWS, "aws", lambda i: i.get("tag", "template"))
panels = (cloud_cards()
          + "".join(journey_html(c["id"]) for c in D.CLOUDS if c["ready"])
          + "".join(az_panel(t) for t in D.AZURE) + "".join(gcp_panel(t) for t in D.GCP)
          + "".join(aws_panel(t) for t in D.AWS))

# Which cloud each panel belongs to, so the hash router can rebuild "#gcp/02-audit-logs-organization"
CLOUDOF = {}
for _t in D.AZURE:
    CLOUDOF[_t["id"]] = "azure"
for _t in D.GCP:
    CLOUDOF[_t["id"]] = "gcp"
for _t in D.AWS:
    CLOUDOF[_t["id"]] = "aws"

TFP = {t["id"]: tf_params(t["id"]) for t in D.GCP}
CFNFILE = {t["id"]: t["file"] for t in D.AWS}

ARMP = {}
BICEPOF = {}
SCOPEOF = {}
for t in D.AZURE:
    f = az_files(t["stem"])
    ARMP[t["id"]] = arm_params(f.get("arm"))
    BICEPOF[t["id"]] = repo_path(f.get("bicep") or f.get("arm") or "")
    SCOPEOF[t["id"]] = t["scope"]

TPL = pathlib.Path(__file__).with_name("site_template.html").read_text()
def js(obj):
    """JSON for embedding in a <script>. A template that contains the literal
    "</script>" would otherwise close the block early and kill every line of JS
    after it -- azure/scripts/gen-pages.py does exactly that."""
    return json.dumps(obj).replace("</", "<\\/")


HTML = (TPL.replace("__MARK__", MARK)
           .replace("__AZNAV__", az_nav).replace("__GCPNAV__", gcp_nav).replace("__AWSNAV__", aws_nav)
           .replace("__PANELS__", panels)
           .replace("__FILES__", js(FILES))
           .replace("__ARMP__", js(ARMP))
           .replace("__BICEPOF__", js(BICEPOF))
           .replace("__SCOPEOF__", js(SCOPEOF))
           .replace("__CLOUDOF__", js(CLOUDOF))
           .replace("__TFP__", js(TFP))
           .replace("__CFNFILE__", js(CFNFILE))
           .replace("__AZRAW__", AZ_RAW).replace("__GCPGH__", GCP_GH).replace("__AWSGH__", AWS_GH))

dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
target = dist / "cloud-onboarding.html"
target.write_text(ent(HTML))
print("  wrote " + str(target) + "  (" + str(round(target.stat().st_size / 1024 / 1024, 2)) + " MB)")
print("  templates inlined: " + str(len(FILES)) + "   azure param sets: " + str(len(ARMP)))
