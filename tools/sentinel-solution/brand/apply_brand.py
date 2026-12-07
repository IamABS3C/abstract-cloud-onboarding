#!/usr/bin/env python3
"""Apply the Abstract Security brand kit to a Sentinel template folder. Idempotent. Standard library only.

    python3 apply_brand.py <folder> [--profile private|marketplace] [--check] [--rename-integration] [--report FILE]
    python3 apply_brand.py --audit                prints the surface table from the registry below

Surfaces are found by JSON shape, never by file name, so the same tool runs on the solution, form, discovery and CCF
packages whatever they are called this week. Generated files are the normal input: this is a post-processor that runs
last in each build. Rebuilding without running it again discards the brand.

It only writes the display fields named in SURFACES. It never changes parameters, outputs, resource names, types or
conditions, ids (solutionId, packageId, contentId, publisherId, offerId), versions, dates, app display names, DCR or
DCE names, or tags. --check exits 1 if anything would change.
"""
import argparse
import base64
import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
SKIP_DIRS = {"lab", "internal", "tests", "evidence", "fixtures", "dist", "__pycache__", ".git", "node_modules", "brand", ".work"}
sys.path.insert(0, str(HERE.parents[2]))
from tools.templates import homes  # noqa: E402  the public homes (tools/templates/homes.json)

IMG_RE = re.compile(r'<img\s[^>]*src="(?:data:image/svg\+xml;base64,[^"]*|https://raw\.githubusercontent\.com/Azure/Azure-Sentinel/[^"]*|'
                    + homes.any_home_raw_pattern() + r'[^"]*)"[^>]*>\s*')
MIRROR_IMG_RE = re.compile(r'<img src="' + homes.hosted_logo_pattern("folder") + r'"[^>]*>\n+')
CLAIM_LINE = re.compile(r"(?i)cost|reduc|\broi\b|dollars")

S = collections.namedtuple("S", "id label requirement source fix mode")
L = "https://learn.microsoft.com/azure/sentinel/isv/"
SURFACES = [
    S("solution.icon", "Content hub solution: contentPackages.icon", "HTML <img> of an SVG shown at 75x75. Marketplace route: SVG at Azure/Azure-Sentinel Logos, <=5 KB, no style/cls/xmlns:xlink/data-name/xlink:href/<title>/<image>, every id a GUID", L + "develop-siem-solutions-overview#add-your-logo (2026-11-08)", "Replace with the official mark (data URI; marketplace profile: Logos URL)", "auto"),
    S("solution.description", "Content hub solution: contentPackages.descriptionHtml", "HTML description; Partner Center description limit 5,000 characters including markup", "https://learn.microsoft.com/partner-center/marketplace-offers/plan-azure-application-offer#offer-listing-details (2026-11-08)", "Factual copy from brand.json, each sentence tied to lab evidence", "auto"),
    S("solution.publisher", "Content hub solution: publisherDisplayName, author, support, providers, source.name", "support.tier 'Partner' for an ISV; Author format 'Organization - email'", L + "develop-siem-solutions-overview#build (2026-11-08)", "Set from brand.json", "auto"),
    S("solution.metadata_file", "SolutionMetadata.json and Data/Solution_*.json", "publisherId and offerId must match Partner Center exactly (not edited); firstPublishDate fixed once; Logo is an <img>; Author 'Organization - email'", L + "develop-siem-solutions-overview#build (2026-11-08)", "Logo, Author, Description, support, providers set; ids and dates untouched", "auto"),
    S("connector.tile", "Data connector definition: connectorUiConfig.logo, publisher, descriptionMarkdown", "title, publisher, descriptionMarkdown required; logo 'path to image file in SVG format', default logo if absent", "https://learn.microsoft.com/azure/sentinel/data-connector-ui-definitions-reference (2026-11-08)", "Replace re-typeset logos with the official mark, set publisher, remove unproven claim words from the description", "auto"),
    S("content.description", "Content hub items: contentTemplates.description per kind", "Display text shown for each content item", L + "develop-siem-solutions-overview#build (2026-11-08)", "Per-kind description from brand.json", "auto"),
    S("rule.metadata", "Rules, hunting queries, workbooks, playbooks: metadata resources (author, support, source)", "Links the item to the solution; support.tier 'Partner' for an ISV", L + "develop-siem-solutions-overview#build (2026-11-08)", "Set from brand.json", "auto"),
    S("rule.names", "Analytics rule and hunting query names and descriptions", "Names under 100 characters, sentence case, no 'Suspicious'; descriptions start 'Identifies' or 'This query searches for', ASCII, 255 characters at most", L + "sentinel-analytic-rules-creation (2026-11-08)", "Not changed: rule names appear in incidents. For a marketplace submission, have the content owner rewrite them", "report"),
    S("workbook.header", "Workbook first text item (header logo and lead sentence)", "Text steps are markdown; a published Microsoft workbook embeds <img> with an https source (Workbooks/MITREAttack.json). A data URI there is unproven", "https://learn.microsoft.com/azure/azure-monitor/visualize/workbooks-create-workbook#add-text (2026-11-08)", "Prepend the mark <img> to the first text item; replace a cost-claim lead sentence with factual copy", "auto"),
    S("workbook.metadata", "WorkbooksMetadata.json: logoFileName, previewImagesFileNames", "Logo SVG in Workbooks/Images/Logos; previews PNG with Black and White in the file names, under Workbooks/Images/Preview (ISV required)", L + "sentinel-workbook-creation#publish-your-workbook-by-using-a-gallery-template (2026-11-08)", "Marketplace route only. Preview PNGs need real workbook screenshots", "manual"),
    S("playbook.metadata", "Logic App template metadata", "title, description, prerequisites, postDeployment, lastUpdateTime, entities, tags, releaseNotes (required), support.tier, author.name", L + "sentinel-playbook-creation#playbook-file-structure-and-packaging-requirements (2026-11-08)", "Filled from brand.json on each template", "auto"),
    S("playbook.connector_icon", "Logic App custom connector icon", "Only when a custom connector is deployed", L + "sentinel-playbook-creation (2026-11-08)", "None deployed; the playbooks use the Microsoft Sentinel connector and HTTP actions", "report"),
    S("form.description", "createUiDefinition: config.basics.description", "Markdown with links documented; Microsoft's own solutions put an <img> at 75px there", "https://learn.microsoft.com/azure/azure-resource-manager/managed-applications/create-uidefinition-overview#config (2026-11-08)", "Prepend the mark <img>; existing wording kept", "auto"),
    S("form.icons", "createUiDefinition and Form view controls, InfoBox", "No image element in either supported element list; InfoBox icon is None/Info/Warning/Error", "https://learn.microsoft.com/azure/azure-resource-manager/templates/form-view-elements (2026-11-08)", "No logo possible; view.properties.title stays the product name", "report"),
    S("templatespec.metadata", "Template Spec: displayName, description", "Free text shown in Template specs", "https://learn.microsoft.com/azure/azure-resource-manager/templates/template-specs (2026-11-08)", "Set from brand.json", "auto"),
    S("arm.metadata", "ARM template root metadata", "Free text; bicep output carries _generator", "https://learn.microsoft.com/azure/azure-resource-manager/templates/syntax (2026-11-08)", "Added where absent and not bicep-generated; stale author string replaced", "auto"),
    S("resource.tags", "Resource tags", "Customer policy; the templates default tags = {}", "main.bicep (read 2026-11-08)", "Never written; recommended values in brand.json", "report"),
    S("entra.app", "Entra application: display name, logo, homepage, info URLs, publisher domain", "Display name is the app-by-script idempotency key: never change the default. Logo 215x215 PNG, solid background, <=100 KB. Graph Bicep lists logo (string), info.marketingUrl/supportUrl/termsOfServiceUrl/privacyStatementUrl, web.homePageUrl; publisherDomain read-only; publisher verification needs Partner Center", "https://learn.microsoft.com/entra/identity/enterprise-apps/application-properties and https://learn.microsoft.com/graph/templates/bicep/reference/applications (2026-11-08)", "assets/entra-app-215.png and brand links; created in the customer's tenant, so publisher domain and verification are not Abstract's to set", "manual"),
    S("keyvault.dcr", "Key Vault, DCE, DCR", "Resource names are behaviour (a new DCR name is a new immutable ID); no display field", "main.bicep (read 2026-11-08)", "Unchanged", "report"),
    S("integration.manifest", "Abstract integration manifest.name", "Internal: loaded by id; name shown in the Abstract catalog", "integration manifest (read 2026-11-08)", "Replaces 'Azure Sentinel' with 'Microsoft Sentinel' only with --rename-integration, after sign-off", "auto"),
    S("integration.icon", "Abstract integration icon.png", "Square PNG, required, fixed name; Abstract's review checks for the 'right vendor logo'", "abstract-integrations reviewing-integration-code (read 2026-11-08)", "Decision needed: the current icon is a Microsoft Sentinel shield", "report"),
    S("readme.deploy", "README and Deploy to Azure button", "Button URL must be a public template URL; generated by tools/templates/links.py from MIRROR", "tools/templates/links.py (read 2026-11-08)", "Not changed: set MIRROR and regenerate once a hosting decision is made", "report"),
    S("discovery.report", "Discovery HTML report header", "Official lockup, inside the SHA-pinned payload", "report/build_html_report.py (read 2026-11-08)", "Verified byte-identical to the official black lockup; no change needed", "report"),
    S("marketplace.media", "Partner Center offer listing logo", "Large PNG 216-350 px square required; Partner Center generates 90 and 48; keep flat, no text on the logo, avoid gradients; transparent background allowed if the mark is not white, black or blue", "https://learn.microsoft.com/partner-center/marketplace-offers/azure-app-offer-listing#add-marketplace-media and https://learn.microsoft.com/partner-center/marketplace-offers/plan-azure-application-offer#offer-listing-details (2026-11-08)", "assets/partner-large-300.png, -medium-90, -small-48 (mark uses the official gradient: see BRAND-GUIDE)", "manual"),
    S("notice.trademarks", "NOTICE file: third-party trademark line", "Microsoft's attribution form; other vendors named", "https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks/usage/general (2026-11-08)", "Line appended once", "auto"),
]
AUTO = {s.id for s in SURFACES if s.mode == "auto"}

# Current state of each surface in the read-only inputs, measured from the files on 2026-11-08.
STATE = {
    "solution.icon": "FIXED 2026-11-08: an <img> string in contentPackages.icon rendered blank in Content hub; a bare data URI renders (measured)",
    "solution.description": "Solution: factual but long. Content pack: 'world's first Composable SIEM', 'cost-reduced' (not proven)",
    "solution.publisher": "Branded; support.link is the bare homepage",
    "solution.metadata_file": "Pack: wrong logo, Author 'Abstract Security - Solutions Engineering', Description lists a Security Copilot plugin ARM does not deploy",
    "connector.tile": "WRONG logo in data URI (dark tile, glow). Description says 'normalized, enriched, reduced' (not proven). Publisher branded",
    "content.description": "GENERIC: '<name> (<kind>) from <solution> <version>'",
    "rule.metadata": "Branded; support.link is the bare homepage",
    "rule.names": "PARTIAL: 'Abstract Security - X' and 'Abstract - Y' mixed",
    "workbook.header": "MISSING logo; lead sentence says 'cost-reduced' on Pipeline Overview, 'volume & cost reduction' on Value & ROI",
    "workbook.metadata": "MISSING: only needed for a marketplace submission; no preview PNGs exist",
    "playbook.metadata": "MISSING in the solution's contentTemplates. Pack: partial, 'Solutions Engineering', 'only a pipeline can offer'",
    "playbook.connector_icon": "N/A: no custom connector",
    "form.description": "FIXED 2026-11-08: every Azure form opens Basics with the hosted mark (a data URI rendered blank, measured), the template title and the brand paragraph, and ends with a support InfoBox",
    "form.icons": "Form view: the same Basics header and support InfoBox as createUiDefinition; view.properties.title is the template title",
    "templatespec.metadata": "Branded",
    "arm.metadata": "CCF: MISSING. Bicep-generated files: n/a (keep _generator). Pack: stale author string",
    "resource.tags": "Default {} by design",
    "entra.app": "GENERIC name 'Abstract-Sentinel-Destination' / 'Abstract Security Sentinel Push Connector'; no logo, homepage or info URLs set",
    "keyvault.dcr": "N/A",
    "integration.manifest": "Name 'Azure Sentinel Destination Plus' uses the retired product name",
    "integration.icon": "Microsoft Sentinel shield (vendor-logo convention), 300x300, 12,503 B",
    "readme.deploy": "Links to IamABS3C/abstract-cloud-templates via tools/templates/links.py MIRROR",
    "discovery.report": "BRANDED: logo byte-identical to official abstract-logo-black.svg (sha256 5cac2cff0ac6)",
    "marketplace.media": "MISSING",
    "notice.trademarks": "MISSING",
}


class Ctx:
    def __init__(self, brand, profile, rename, template=None):
        self.b = brand
        self.profile = profile
        self.rename = rename
        svg = (HERE / brand["assets"]["logoSvg"]).read_bytes()
        self.mark_uri = "data:image/svg+xml;base64," + base64.b64encode(svg).decode()
        # The mark as published in this template's own folder on the public mirror (None when no template is named).
        self.template = template
        # A form with no template folder of its own (the CCF push package) names the folder whose published lockup it loads.
        logo_folder = ((brand.get("forms") or {}).get("templates", {}).get(template) or {}).get("logoFolder", template)
        self.hosted_logo = hosted_logo_url(brand, logo_folder) if template else None
        # Portal forms load the lockup for light backgrounds from the same folder (hosting.formLogoFile).
        self.form_logo_url = hosted_logo_url(brand, logo_folder, brand["hosting"]["formLogoFile"]) if template else None
        src = brand["marketplace"]["logoUrl"] if profile == "marketplace" else self.mark_uri
        self.icon_img = f'<img src="{src}" width="75px" height="75px">'
        # Content hub puts contentPackages.icon straight into an <img src>: an HTML <img> string there is a broken
        # image (measured 2026-11-08), a bare data URI renders. Microsoft's packaging tool wants the <img> form.
        self.package_icon = self.icon_img if profile == "marketplace" else self.mark_uri
        # Workbook text items show a data: URI as a broken image (measured 2026-11-08), so the header uses an https mark:
        # the white-background lockup from the template folder (private), or the Logos URL (marketplace).
        self.header_logo = brand["marketplace"]["logoUrl"] if profile == "marketplace" else self.form_logo_url
        self.report = collections.Counter()
        self.skips = []

    def hit(self, sid, file):
        self.report[(sid, str(file))] += 1

    def skip(self, sid, file, why):
        self.skips.append((sid, str(file), why))


def hosted_logo_url(brand, template, file=None):
    """The lockup published in the template's folder, in the template's public home (tools/templates/homes.json)."""
    return homes.raw_file(f"templates/azure/{template}/{file or brand['hosting']['logoFile']}")


def wordmark_img(brand, url):
    """The full lockup for wordmark surfaces: the white lockup on a dark plate, legible on the portal's light and dark themes."""
    return f'<img src="{url}" height="36" alt="{brand["product"]["shortName"]}" style="{brand["hosting"]["plateStyle"]}">'


def deref(ctx, value):
    prefix = "@descriptions."
    return ctx.b["descriptions"][value[len(prefix):]] if value.startswith(prefix) else value


def replace_claims(ctx, text):
    for pat, repl in ctx.b["copyReplacements"]:
        text = re.sub(pat, repl, text)
    return text


def detect_style(text):
    """Find the json.dumps arguments that reproduce this file, so a rewrite changes only the fields it means to."""
    obj = json.loads(text)
    for style in ({"indent": 2}, {"indent": 2, "ensure_ascii": False}, {"indent": 4}, {"indent": 1}, {},
                  {"ensure_ascii": False}, {"separators": (",", ":")}, {"separators": (",", ":"), "ensure_ascii": False}):
        for tail in ("", "\n"):
            if json.dumps(obj, **style) + tail == text:
                return style, tail
    return {"indent": 2}, "\n" if text.endswith("\n") else ""


def apply_workbook_text(ctx, serialized, file, name):
    try:
        wb = json.loads(serialized)
    except json.JSONDecodeError:
        return serialized
    if not isinstance(wb, dict) or not str(wb.get("version", "")).startswith("Notebook"):
        return serialized
    style, tail = detect_style(serialized)
    first = next((i for i in wb.get("items") or [] if i.get("type") == 1 and isinstance(i.get("content", {}).get("json"), str)), None)
    if first is None:
        ctx.skip("workbook.header", file, "no text item")
        return serialized
    # A header that already loads a template folder's published mark keeps it: a module nested in another template
    # (the discovery workbook inside the solution) points at its own folder, whichever generator brands it last.
    kept = MIRROR_IMG_RE.match(first["content"]["json"]) if ctx.profile == "private" else None
    text = first["content"]["json"][kept.end():] if kept else IMG_RE.sub("", first["content"]["json"], count=1)
    lines = text.split("\n")
    lead = next((v["lead"] for k, v in ctx.b["workbooks"].items() if k in lines[0]), None)
    if lead and len(lines) > 1 and lines[0].startswith("#") and CLAIM_LINE.search(lines[1]):
        lines[1] = lead
    # Measured 2026-11-08 in the Azure portal: a workbook text item shows a data: URI image as a broken image with its alt
    # text. Only an https mark is put in the header: the template folder's published copy, or the Logos URL (marketplace).
    if kept:      # keep the folder the header already loads from, in the current logo and plate
        img = light_logo_img(ctx.b, hosted_logo_url(ctx.b, kept.group("folder"), ctx.b["hosting"]["formLogoFile"])) + "\n\n"
    elif not ctx.header_logo:
        img = ""
    elif ctx.profile == "marketplace":
        img = wordmark_img(ctx.b, ctx.header_logo) + "\n\n"
    else:
        img = light_logo_img(ctx.b, ctx.header_logo) + "\n\n"
    first["content"]["json"] = img + "\n".join(lines)
    ctx.hit("workbook.header", file)
    return json.dumps(wb, **style) + tail


# The solution's one version number (build_content.py VERSION): playbook release notes carry it on every surface.
_VERSION_SRC = HERE.parent / "build_content.py"
SOLUTION_VERSION = (re.search(r'^VERSION = "([^"]+)"', _VERSION_SRC.read_text(), re.M).group(1)
                    if _VERSION_SRC.is_file() else None)


def playbook_metadata(ctx, key, existing, version=None):
    """The playbook's metadata from brand.json, found by its Logic App name or by its title (the content template's
    display name). Release notes carry the content template's version, so every surface shows one number."""
    p = ctx.b["playbooks"].get(key) or next((v for v in ctx.b["playbooks"].values() if v.get("title") == key), None)
    if p is None:
        return None
    m = dict(existing or {})
    m.update(p)
    m.update({k: v for k, v in ctx.b["playbookDefaults"].items() if not k.startswith("_")})
    version = version or SOLUTION_VERSION
    if version:
        m["releaseNotes"] = json.loads(json.dumps(m.get("releaseNotes", [])).replace("@version", str(version)))
    return m


def apply_connector_ui(ctx, ui, file):
    if isinstance(ui.get("logo"), str) and ui["logo"].startswith("data:image"):
        ui["logo"] = ctx.mark_uri
    if "publisher" in ui:
        ui["publisher"] = ctx.b["product"]["publisher"]
    if "descriptionMarkdown" in ui:
        ui["descriptionMarkdown"] = replace_claims(ctx, ui["descriptionMarkdown"])
    ctx.hit("connector.tile", file)


def apply_arm(ctx, doc, file, root=False):
    b = ctx.b
    v = doc.get("variables") or {}
    if isinstance(v.get("logo"), str) and v["logo"].startswith("data:image"):
        v["logo"] = ctx.mark_uri
        ctx.hit("connector.tile", file)
    lp = (doc.get("parameters") or {}).get("logoUrl")
    if isinstance(lp, dict) and isinstance(lp.get("defaultValue"), str) and lp["defaultValue"].startswith("data:image"):
        lp["defaultValue"] = ctx.mark_uri
        ctx.hit("connector.tile", file)
    for name, val in list(v.items()):      # documents stored as strings, as in the Template Spec installer
        if isinstance(val, str) and val[:1] == "{" and name != "logo":
            try:
                inner = json.loads(val)
            except json.JSONDecodeError:
                continue
            if is_arm(inner) or is_form(inner):
                style, tail = detect_style(val)
                apply_doc(ctx, inner, file)
                v[name] = json.dumps(inner, **style) + tail
            elif is_notebook(inner):            # bicep loadTextContent of a workbook file
                v[name] = apply_workbook_text(ctx, val, file, None)
    for r in doc.get("resources") or []:
        t = r.get("type", "")
        p = r.get("properties") if isinstance(r.get("properties"), dict) else {}
        if t.endswith("/contentPackages"):
            apply_content_package(ctx, p, file)
        elif t.endswith("/contentTemplates"):
            kind = p.get("contentKind")
            # A generator's own per-item description is kept; the generic "<name> (<kind>) from <solution> <version>" one is
            # replaced by the kind's text. The item's name is shown beside it; never repeat it.
            if kind in b["byAsset"] and (not p.get("description") or f"({kind}) from " in p["description"]):
                p["description"] = b["byAsset"][kind]
                ctx.hit("content.description", file)
            mt = p.get("mainTemplate")
            if isinstance(mt, dict):
                if kind == "Playbook":
                    m = playbook_metadata(ctx, p.get("displayName"), mt.get("metadata"), p.get("version"))
                    if m is None:
                        ctx.skip("playbook.metadata", file, f"no copy for {p.get('displayName')}")
                    else:
                        mt["metadata"] = m
                        ctx.hit("playbook.metadata", file)
                apply_arm(ctx, mt, file)
        elif t.endswith("/deployments") and isinstance(p.get("template"), dict):
            apply_arm(ctx, p["template"], file)
        elif t.endswith("/templateSpecs"):
            p["displayName"] = b["product"]["name"]
            p["description"] = b["descriptions"]["short"]
            ctx.hit("templatespec.metadata", file)
        elif t.endswith("/metadata") and ("author" in p or "support" in p):
            if "author" in p:
                p["author"] = dict(b["author"])
            if "support" in p:
                p["support"] = dict(b["support"])
            ctx.hit("rule.metadata", file)
        elif t.lower().endswith("/workbooks") and isinstance(p.get("serializedData"), str):
            p["serializedData"] = apply_workbook_text(ctx, p["serializedData"], file, p.get("displayName"))
        if isinstance(p.get("connectorUiConfig"), dict):
            apply_connector_ui(ctx, p["connectorUiConfig"], file)
    if root:
        apply_root(ctx, doc, file)


def apply_content_package(ctx, p, file):
    b = ctx.b
    if "icon" in p:
        p["icon"] = ctx.package_icon
    ctx.hit("solution.icon", file)
    pkg = b["packages"].get(p.get("displayName", ""))
    if pkg:
        p["descriptionHtml"] = deref(ctx, pkg["descriptionHtml"])
        ctx.hit("solution.description", file)
    else:
        ctx.skip("solution.description", file, f"package '{p.get('displayName')}' keeps its own description")
    if "descriptionHtml" in p:
        p["descriptionHtml"] = replace_claims(ctx, p["descriptionHtml"])
    p["publisherDisplayName"] = b["product"]["publisher"]
    if isinstance(p.get("author"), dict):
        p["author"]["name"] = b["author"]["name"]
        if not str(p["author"].get("email", "")).startswith("["):
            p["author"]["email"] = b["author"]["email"]
    if isinstance(p.get("support"), dict):
        p["support"].update(b["support"])
    p["providers"] = list(b["product"]["providers"])
    if isinstance(p.get("source"), dict) and p["source"].get("name") == b["product"]["shortName"]:
        p["source"]["name"] = p.get("displayName", p["source"]["name"])
    ctx.hit("solution.publisher", file)


def apply_root(ctx, doc, file):
    b = ctx.b
    wf = [r for r in doc.get("resources") or [] if r.get("type", "").endswith("/workflows")]
    pname = ((doc.get("parameters") or {}).get("PlaybookName") or {}).get("defaultValue")
    md = doc.get("metadata")
    if wf and isinstance(pname, str):
        m = playbook_metadata(ctx, pname, md)
        if m is None:
            ctx.skip("playbook.metadata", file, f"no copy for {pname}; author string only")
            if isinstance((md or {}).get("author"), str) and "Solutions Engineering" in md["author"]:
                md["author"] = b["authorString"]
                ctx.hit("arm.metadata", file)
        else:
            doc["metadata"] = m
            ctx.hit("playbook.metadata", file)
        return
    if md is None or ("_generator" not in md and "description" not in md):
        doc.setdefault("metadata", {})["description"] = b["descriptions"]["short"]
        ctx.hit("arm.metadata", file)
    if isinstance(doc.get("metadata", {}).get("author"), str) and "Solutions Engineering" in doc["metadata"]["author"]:
        doc["metadata"]["author"] = b["authorString"]
        ctx.hit("arm.metadata", file)


MD_IMG_RE = re.compile(r'^!\[[^\]]*\]\([^)]*\)\s*')
LEGACY_FORM_HEADER = re.compile(r'^# ABSTRACT SECURITY\n.*?\n---\n+', re.S)
LEGACY_FORM_LINES = re.compile(r'(?m)^(?:\*\*Abstract Security\*\* — the Security Data Pipeline Platform\.|This Microsoft Sentinel solution makes .*|\[Abstract Security\]\(https://abstract\.security\) · \[Documentation\]\([^)]*\))\n*')


def light_logo_img(brand, url):
    """The lockup for light backgrounds on a white plate (brand.json hosting.form*), for portal forms and workbook headers.
    The plate keeps it legible on the portal's dark theme; a workbook cannot follow the portal theme."""
    h = brand["hosting"]
    return f'<img src="{url}" height="{h["formLogoHeight"]}" alt="{brand["product"]["shortName"]}" style="{h["formPlateStyle"]}">'


def form_logo(ctx):
    return light_logo_img(ctx.b, ctx.form_logo_url)


def _form_variant(doc, variants):
    """A preset form's variant: its choiceInfo line reads 'This wizard sets up: <label>.' and the label names a variant."""
    if not variants or not is_cui(doc):
        return None
    info = next((e for e in doc.get("parameters", {}).get("basics", []) if e.get("name") == "choiceInfo"), None)
    text = str(((info or {}).get("options") or {}).get("text", ""))
    return next((v for label, v in variants.items() if text.startswith(f"This wizard sets up: {label}.")), None)


def _form_details(text, entry, descriptions=None):
    """The form's own guidance with every brand header (current or legacy) taken off, so rebranding is idempotent."""
    text = text or ""
    descriptions = descriptions or [entry["description"]]
    for _ in range(3):
        text = IMG_RE.sub("", text, count=1) if IMG_RE.match(text) else MD_IMG_RE.sub("", text, count=1)
        text = text.lstrip()
        # the header under ANY title, so a renamed form keeps one header instead of gaining a second one
        head = re.match(r"\*\*[^*\n]+\*\*\n\n(?:" + "|".join(re.escape(d) for d in descriptions) + ")", text)
        if head:
            text = text[head.end():].lstrip()
        text = LEGACY_FORM_HEADER.sub("", text).lstrip()
        text = LEGACY_FORM_LINES.sub("", text).strip()
    return text


def brand_form(ctx, doc, file):
    """Basics opens with the hosted mark, the title and the brand paragraph; it ends with the support InfoBox. Never
    touches outputs, other elements or their order. Returns False when the template has no entry in brand.json forms."""
    entry = ctx.b.get("forms", {}).get("templates", {}).get(ctx.template or "")
    if not entry or not ctx.hosted_logo:
        ctx.skip("form.description", file, f"no forms entry for template {ctx.template!r}")
        return False
    variants = {k: v for k, v in (entry.get("variants") or {}).items() if not k.startswith("_")}
    every_description = [entry["description"]] + [v["description"] for v in variants.values()]
    variant = _form_variant(doc, variants)
    if variant:
        entry = {**entry, **variant}
    if is_cui(doc):
        params = doc.setdefault("parameters", {})
        target = params.setdefault("config", {}).setdefault("basics", {})
        elements = params.setdefault("basics", [])
    else:
        props = doc["view"]["properties"]
        props["title"] = entry["title"]
        target = props["steps"][0]
        elements = target.setdefault("elements", [])
    details = _form_details(target.get("description", ""), entry, every_description)
    logo = (f'![{ctx.b["product"]["shortName"]}]({ctx.form_logo_url})' if entry.get("logoMarkdown") else form_logo(ctx))
    target["description"] = f'{logo}\n\n**{entry["title"]}**\n\n{entry["description"]}' + (f"\n\n{details}" if details else "")
    sup = ctx.b["forms"]["support"]
    elements[:] = [e for e in elements if e.get("name") != sup["name"]]
    elements.append({"name": sup["name"], "type": "Microsoft.Common.InfoBox", "visible": True,
                     "options": {"icon": "None", "text": sup["text"], "uri": sup["uri"]}})
    ctx.hit("form.description", file)
    return True


def is_arm(doc):
    return isinstance(doc, dict) and "deploymentTemplate.json" in str(doc.get("$schema", "")) and "resources" in doc


def is_cui(doc):
    return isinstance(doc, dict) and doc.get("handler") == "Microsoft.Azure.CreateUIDef"


def is_form(doc):
    return isinstance(doc, dict) and isinstance(doc.get("view"), dict) and doc["view"].get("kind") == "Form"


def is_solution_meta(doc):
    return isinstance(doc, dict) and ("offerId" in doc or "publisherId" in doc)


def is_notebook(doc):
    return isinstance(doc, dict) and str(doc.get("version", "")).startswith("Notebook") and isinstance(doc.get("items"), list)


def is_manifest(doc, path):
    return isinstance(doc, dict) and path.name == "manifest.json" and {"id", "mode", "type", "version"} <= set(doc)


def apply_doc(ctx, doc, file, root=False):
    if is_arm(doc):
        apply_arm(ctx, doc, file, root=root)
    elif is_notebook(doc):                       # a standalone workbook source such as payload/workbook.json
        text = json.dumps(doc)
        doc.clear()
        doc.update(json.loads(apply_workbook_text(ctx, text, file, None)))
    elif is_cui(doc) or is_form(doc):
        # Measured 2026-11-08 in the portal: a data: URI <img> in a form description renders blank, an https SVG renders.
        if not brand_form(ctx, doc, file) and is_cui(doc):
            d = doc.get("parameters", {}).get("config", {}).get("basics", {})
            if isinstance(d.get("description"), str):
                d["description"] = ctx.icon_img + "\n\n" + IMG_RE.sub("", d["description"], count=1)
                ctx.hit("form.description", file)
    elif isinstance((doc.get("properties") or {}).get("connectorUiConfig") if isinstance(doc, dict) else None, dict):
        apply_connector_ui(ctx, doc["properties"]["connectorUiConfig"], file)
    elif is_solution_meta(doc):
        if "Logo" in doc:      # read only by Microsoft's packaging tool, which requires the Logos URL
            doc["Logo"] = f'<img src="{ctx.b["marketplace"]["logoUrl"]}" width="75px" height="75px">'
        if "Author" in doc:
            doc["Author"] = ctx.b["authorString"]
        if "Description" in doc:
            doc["Description"] = ctx.b["solutionFiles"].get(doc.get("Name"), ctx.b["descriptions"]["long"])
        if isinstance(doc.get("support"), dict):
            doc["support"].update(ctx.b["support"])
        if "providers" in doc:
            doc["providers"] = list(ctx.b["product"]["providers"])
        ctx.hit("solution.metadata_file", file)


def apply_manifest(ctx, doc, file):
    name = doc.get("name", "")
    if "Azure Sentinel" in name:
        if ctx.rename:
            doc["name"] = name.replace("Azure Sentinel", "Microsoft Sentinel")
            ctx.hit("integration.manifest", file)
        else:
            ctx.skip("integration.manifest", file, f"'{name}' is a catalog name; rerun with --rename-integration after sign-off")


def apply_notice(ctx, path):
    text = path.read_text()
    line = ctx.b["notices"]["thirdPartyTrademarks"]
    new = text if line in text else text.rstrip("\n") + "\n\nTrademarks\n----------\n" + line + "\n"
    ctx.hit("notice.trademarks", path)
    return new


def brand_document(doc, profile="private", template=None):
    """Brand one parsed document in place and return it. For generators: call this before writing or comparing.
    template is the Azure template folder id whose published lockup (brand.json hosting) the https surfaces load."""
    ctx = Ctx(json.loads((HERE / "brand.json").read_text()), profile, False, template)
    apply_doc(ctx, doc, pathlib.Path("<document>"), root=True)
    return doc


def brand_text(text, profile="private", template=None):
    """Same for a JSON string, keeping the string's own formatting."""
    doc = json.loads(text)
    style, tail = detect_style(text)
    original = json.dumps(doc)
    brand_document(doc, profile, template)
    return text if json.dumps(doc) == original else json.dumps(doc, **style) + tail


def iter_files(root):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not (set(p.relative_to(root).parts[:-1]) & SKIP_DIRS):
            yield p


def run(target, brand, profile, check, rename):
    # The Azure template folder the target is, or is inside of (templates/azure/<id>[/...]).
    template = next((d.name for d in [target.resolve(), *target.resolve().parents] if d.parent.name == "azure"), None)
    ctx = Ctx(brand, profile, rename, template)
    changed = []
    for path in iter_files(target):
        if path.name in ("NOTICE", "NOTICE.md"):
            before = path.read_text()
            new = apply_notice(ctx, path)
            if new != before:
                changed.append(path)
                if not check:
                    path.write_text(new)
            continue
        if path.suffix != ".json":
            continue
        before = path.read_text()
        try:
            doc = json.loads(before)
        except json.JSONDecodeError:
            continue
        if not isinstance(doc, dict):
            continue
        original = json.dumps(doc)
        if is_manifest(doc, path):
            apply_manifest(ctx, doc, path)
        else:
            apply_doc(ctx, doc, path, root=True)
        if json.dumps(doc) == original:         # no brand field changed: leave the file exactly as it was
            continue
        style, tail = detect_style(before)
        after = json.dumps(doc, **style) + tail
        if json.dumps(json.loads(before), **style) + tail != before:
            ctx.skip("format", path, "file has no reproducible JSON style; rewritten with indent=2")
        changed.append(path)
        if not check:
            path.write_text(after)
    return ctx, changed


def logo_folders(azure):
    """Azure template folders that show the mark: every folder with a portal form, plus the discovery template (workbook)."""
    forms = [f.parent for f in [*azure.glob("*/createUiDefinition.json"), *azure.glob("*/uiFormDefinition.json")]]
    workbooks = [f.parent.parent for f in azure.glob("*/payload/workbook.json")]
    return sorted({d for d in forms + workbooks if not d.name.startswith("_")})


def sync_logos(azure, check=False):
    """Copy the hosted lockups (hosting.logoAsset as logoFile, hosting.formLogoAsset as formLogoFile) byte for byte into each folder. Returns the folders that differed."""
    brand = json.loads((HERE / "brand.json").read_text())
    h = brand["hosting"]
    logos = {h["logoFile"]: (HERE / h["logoAsset"]).read_bytes(), h["formLogoFile"]: (HERE / h["formLogoAsset"]).read_bytes()}
    stale = []
    for folder in logo_folders(azure):
        for name, logo in logos.items():
            dest = folder / name
            if not dest.is_file() or dest.read_bytes() != logo:
                stale.append(folder)
                if not check:
                    dest.write_bytes(logo)
        old = folder / "abstract-mark.svg"          # the icon-only copy the wordmark replaced
        if old.is_file():
            stale.append(folder)
            if not check:
                old.unlink()
    return stale


def form_files(azure):
    return sorted([*azure.glob("*/createUiDefinition.json"), *azure.glob("*/uiFormDefinition.json"),
                   *azure.glob("*/content/template-spec/uiFormDefinition.json")])


def brand_forms(azure, check=False):
    """Brand each form with its own folder's entry. Formatting of the file is kept where it can be reproduced."""
    brand = json.loads((HERE / "brand.json").read_text())
    changed = []
    for f in form_files(azure):
        template = f.relative_to(azure).parts[0]
        before = f.read_text(encoding="utf-8")
        doc = json.loads(before)
        original = json.dumps(doc)
        ctx = Ctx(brand, "private", False, template)
        apply_doc(ctx, doc, f)
        if json.dumps(doc) == original:
            continue
        style, tail = detect_style(before)
        changed.append(f.relative_to(azure))
        if not check:
            f.write_text(json.dumps(doc, **style) + tail, encoding="utf-8")
    return changed


def audit_table():
    print("| Surface | Requirement | Source | Current state | Fix | Mode |")
    print("|---|---|---|---|---|---|")
    for s in SURFACES:
        print(f"| {s.label} | {s.requirement} | {s.source} | {STATE[s.id]} | {s.fix} | {s.mode} |")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?")
    ap.add_argument("--profile", choices=["private", "marketplace"], default="private")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--rename-integration", action="store_true")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--sync-logos", metavar="AZURE_DIR", help="copy the official mark into every Azure template folder that shows it")
    ap.add_argument("--forms", metavar="AZURE_DIR", help="brand every top-level portal form under AZURE_DIR (logo, title, paragraph, support box)")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    if a.audit:
        audit_table()
        return 0
    if a.forms:
        changed = brand_forms(pathlib.Path(a.forms), a.check)
        print(f"{len(changed)} form(s) {'would change' if a.check else 'changed'}: {', '.join(str(c) for c in changed)}")
        return 1 if (a.check and changed) else 0
    if a.sync_logos:
        stale = sync_logos(pathlib.Path(a.sync_logos), a.check)
        print(f"{len(stale)} folder(s) {'stale' if a.check else 'updated'}: {', '.join(f.name for f in stale)}")
        return 1 if (a.check and stale) else 0
    if not a.target:
        ap.error("a target folder is required")
    brand = json.loads((HERE / "brand.json").read_text())
    target = pathlib.Path(a.target)
    if not target.is_dir():
        ap.error(f"{target} is not a folder")
    ctx, changed = run(target, brand, a.profile, a.check, a.rename_integration)
    summary = collections.Counter()
    for (sid, _), n in ctx.report.items():
        summary[sid] += n
    print(f"{target}: {len(changed)} file(s) {'would change' if a.check else 'changed'}")
    for sid in sorted(summary):
        print(f"  {sid}: {summary[sid]}")
    for sid, f, why in ctx.skips:
        print(f"  SKIP {sid} {pathlib.Path(f).name}: {why}")
    if a.report:
        pathlib.Path(a.report).write_text(json.dumps({"changed": [str(p) for p in changed],
                                                      "applied": {f"{s}::{f}": n for (s, f), n in ctx.report.items()},
                                                      "skipped": ctx.skips}, indent=2))
    return 1 if (a.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
