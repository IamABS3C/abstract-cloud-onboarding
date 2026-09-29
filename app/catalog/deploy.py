"""How each template is deployed, what picture shows it, and the zip a person downloads.

Kept apart from build_catalog.py so the rules for buttons live in one reviewable place:

* Deploy to Azure buttons point at the PUBLIC copy of the template in Abstract-MS-Azure-.
  A button that serves a different file than the one on the page is the worst failure this
  app could have, so `verify_public()` fetches every public file and compares its sha256
  with the file here; the build fails on any difference.
* Launch Stack (AWS) is built at click time from a short-lived presigned URL, so no bucket
  is public. The multi-source master stack and StackSets are excluded: the master needs its
  child templates hosted under one base URL, and StackSets is a script.
* Every template has a cloud shell path: a one-line command that downloads its zip.
"""
from __future__ import annotations

import hashlib
import io
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

AZURE_PUBLIC_RAW = "https://raw.githubusercontent.com/IamABS3C/Abstract-MS-Azure-/main/solutions/templates/"
AZURE_PORTAL = "https://portal.azure.com/#create/Microsoft.Template/uri/"
# The templates the public repo publishes a button for (its solutions/solution.manifest.json).
# The Graph variant is CLI only there: Microsoft Graph Bicep has no portal path.
AZURE_BUTTONS = {
    "source/eventhub-source", "subscription/activitylog", "policy/abstract-logstreams-policy",
    "monitoring/pipeline-health-alerts", "tenant/entra-diagnostics", "automation/abstract-appreg-automation",
    "policy/abstract-appreg-policy", "destinations/eventhub-destination", "destinations/sentinel-destination",
    "destinations/sentinel-destination-with-app",
}
NO_LAUNCH_STACK = {"aws.multi-source", "aws.stacksets"}

# Diagrams made before entry ids were the file names.
LEGACY_DIAGRAMS = {
    "azure.event-hub.source": "azure-eventhub-source", "azure.activity-log.subscription": "azure-activity-log-subscription",
    "azure.entra.diagnostics": "azure-entra-diagnostics", "azure.event-hub.health-alerts": "azure-eventhub-health-alerts",
    "azure.policy.log-streams": "azure-policy-at-scale", "gcp.pubsub.audit-logs": "gcp-orgwide-audit-logs",
    "gcp.gcs.pubsub-notifications": "gcs-pubsub-notifications",
}


def enc(url: str) -> str:
    return urllib.parse.quote(url, safe="")


def diagram_for(root: Path, entry_id: str) -> str | None:
    """The rendered PNG. (An SVG from draw.io can reference images by relative path, which an
    <img> loaded from a data: URL cannot follow; the PNG has everything baked in.)"""
    for stem in (entry_id, LEGACY_DIAGRAMS.get(entry_id)):
        if stem and (root / "assets/diagrams" / f"{stem}.png").is_file():
            return f"assets/diagrams/{stem}.png"
    return None


def azure_button(root: Path, e: dict) -> dict | None:
    """The portal URL for an Azure entry, and the public files it serves, or None."""
    for f in e.get("formats") or []:
        p = f["path"]
        if not p.startswith("templates/azure/bicep/") or not p.endswith((".azuredeploy.json", ".bicep")):
            continue
        rel = p.removeprefix("templates/azure/bicep/").removesuffix(".azuredeploy.json").removesuffix(".bicep")
        if rel not in AZURE_BUTTONS:
            continue
        local = f"templates/azure/bicep/{rel}"
        pairs = [(f"{local}.azuredeploy.json", f"{AZURE_PUBLIC_RAW}{rel}.azuredeploy.json")]
        url = AZURE_PORTAL + enc(pairs[0][1])
        for suffix, seg in ((".createUiDefinition.json", "createUIDefinitionUri"), (".uiFormDefinition.json", "uiFormDefinitionUri")):
            if (root / f"{local}{suffix}").is_file():
                pairs.append((f"{local}{suffix}", f"{AZURE_PUBLIC_RAW}{rel}{suffix}"))
                url += f"/{seg}/{enc(pairs[-1][1])}"
                break
        return {"url": url, "public": [{"local": a, "raw": b} for a, b in pairs]}
    return None


def verify_public(root: Path, buttons: list[dict]) -> list[str]:
    """Every public file behind a button must be byte-identical to the file here."""
    problems = []
    for b in buttons:
        for pair in b["public"]:
            try:
                with urllib.request.urlopen(pair["raw"], timeout=20) as r:
                    public = r.read()
            except Exception as x:  # a button whose file cannot be fetched is broken
                problems.append(f"{pair['raw']}: {x}")
                continue
            local = (root / pair["local"]).read_bytes()
            if hashlib.sha256(public).digest() != hashlib.sha256(local).digest():
                problems.append(f"{pair['raw']} differs from {pair['local']} — sync Abstract-MS-Azure- first")
    return problems


def zip_paths(e: dict, f: dict) -> list[str]:
    """A format's files; the recommended one also brings its dependencies and any file its deploy steps name."""
    paths = list(f["files"])
    if f.get("recommended"):
        paths += e.get("depends_on_files") or []
        cmd = e.get("deploy_command") or ""
        for other in e["formats"]:
            if other is not f and other["path"] in cmd:
                paths += other["files"]
    return sorted(set(paths))


def readme(e: dict, f: dict, source: dict) -> str:
    """The README in every download: what the template page says, short."""
    L = [f"# {e['title']}", "", e.get("summary", ""), "",
         f"Format: {f['label']} (`{f['path']}`). From {source['repo']} @ {source['commit']}.", ""]

    def section(title, items):
        if items:
            L.extend([f"## {title}", "", *[f"- {x}" for x in items], ""])

    section("Before you start", e.get("prerequisites"))
    section("Creates", e.get("creates"))
    section("Never touches", e.get("never_touches"))
    section("Permissions", [f"{p['who']}: {p['role']} on {p['scope']}" for p in e.get("permissions") or []])
    if e.get("deploy_command"):
        L.extend(["## Deploy", "", "```bash", e["deploy_command"].strip(), "```", ""])
    req = [p for p in f.get("parameters") or [] if p.get("required") and not p.get("secret")]
    section("Required parameters", [f"`{p['name']}` — {p['description'].split('. ')[0]}" if p.get("description") else f"`{p['name']}`" for p in req])
    section("Secrets (set at deploy time, never commit)", [f"`{p['name']}`" for p in f.get("parameters") or [] if p.get("secret")])
    section("Verify", [f"{v['check']}" + (f": `{v['command'].strip().splitlines()[0]}`" if v.get("command") else "") for v in e.get("verification") or []])
    return "\n".join(L).rstrip() + "\n"


def build_zip(root: Path, e: dict, f: dict, source: dict) -> bytes:
    """Deterministic: fixed timestamps and order, so the same inputs give the same bytes."""
    buf = io.BytesIO()
    folder = f"{e['id']}-{f['kind']}"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in zip_paths(e, f):
            info = zipfile.ZipInfo(f"{folder}/{rel}", date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o755 if rel.endswith(".sh") else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (root / rel).read_bytes())
        info = zipfile.ZipInfo(f"{folder}/README.md", date_time=(2026, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, readme(e, f, source))
    return buf.getvalue()


def build_guide_zip(root: Path, cloud: str, g: dict) -> tuple[bytes, str]:
    """The guided setup as one folder laid out like the cloud's template repo."""
    prefix = {"gcp": "templates/gcp/terraform/"}[cloud]
    folder = f"abstract-{cloud}-setup"
    paths: list[str] = []
    for p in g["ship"] + [prefix + g["walkthrough"]]:
        q = root / p
        paths += [str(f.relative_to(root)) for f in sorted(q.rglob("*")) if f.is_file()] if q.is_dir() else [p]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(set(paths)):
            if ".terraform" in rel or rel.endswith((".tfstate", ".tfvars", ".backup")) or "abstract.auto.tfvars" in rel:
                continue
            info = zipfile.ZipInfo(f"{folder}/{rel.removeprefix(prefix)}", date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o755 if rel.endswith(".sh") else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (root / rel).read_bytes())
    return buf.getvalue(), folder
