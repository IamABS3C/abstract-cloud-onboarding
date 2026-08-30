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
        out.append({"name": name, "type": spec.get("type", "string"),
                    "required": "defaultValue" not in spec,
                    "default": spec.get("defaultValue", ""),
                    "allowed": spec.get("allowedValues"),
                    "desc": ((spec.get("metadata") or {}).get("description") or "")[:180]})
    out.sort(key=lambda p: (not p["required"], p["name"]))
    return out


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
    req = [p for p in ps if p["required"]][:10]
    if req:
        rows = ""
        for p in req:
            if p.get("allowed"):
                field = '<select data-p="' + p["name"] + '">' + "".join(
                    "<option>" + str(a) + "</option>" for a in p["allowed"]) + "</select>"
            else:
                dv = p["default"] if isinstance(p["default"], str) else ""
                field = ('<input data-p="' + p["name"] + '" placeholder="' + p["type"]
                         + '" value="' + dv + '">')
            rows += ('<label class="pf"><span class="pfn">' + p["name"] + ' *</span>'
                     '<span class="pfd">' + (p["desc"] or p["type"]) + '</span>' + field + '</label>')
        builder = sub("Build your parameters", "grid",
                      '<p class="fine">' + str(len(req)) + ' required of ' + str(len(ps))
                      + ' total. Fill these in, then copy the parameters file or the ready-to-run '
                        'command.</p><div class="pform" data-t="' + t["id"] + '">' + rows + '</div>'
                      '<div class="pout"><div class="vbar"><div class="vtabs">'
                      '<button class="ptab" data-t="' + t["id"] + '" data-m="json" aria-selected="true">'
                      'parameters.json</button>'
                      '<button class="ptab" data-t="' + t["id"] + '" data-m="cli">az command</button>'
                      '</div><div class="vacts"><button class="vbtn" data-act="pcopy" data-t="'
                      + t["id"] + '">Copy</button></div></div>'
                      '<pre class="vbody"><code id="po-' + t["id"] + '"></code></pre></div>')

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


az_nav = nav(D.AZURE, "azure", lambda i: D.SCOPES[i["scope"]][0])
gcp_nav = nav(D.GCP, "gcp", lambda i: i["id"].split("-")[0])
aws_nav = nav(D.AWS, "aws", lambda i: i.get("tag", "template"))
panels = ("".join(az_panel(t) for t in D.AZURE) + "".join(gcp_panel(t) for t in D.GCP)
          + "".join(aws_panel(t) for t in D.AWS))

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
           .replace("__AZRAW__", AZ_RAW).replace("__GCPGH__", GCP_GH).replace("__AWSGH__", AWS_GH))

dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
target = dist / "cloud-onboarding.html"
target.write_text(ent(HTML))
print("  wrote " + str(target) + "  (" + str(round(target.stat().st_size / 1024 / 1024, 2)) + " MB)")
print("  templates inlined: " + str(len(FILES)) + "   azure param sets: " + str(len(ARMP)))
