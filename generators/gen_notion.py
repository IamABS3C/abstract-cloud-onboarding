#!/usr/bin/env python3
"""Corpus -> Notion sync planner + registry.

WHY THIS IS A PLANNER AND NOT A CLIENT
--------------------------------------
This workspace forbids Notion integrations AND personal access tokens, so there
is no API path from Python. The MCP connector is the only write path, and it
lives in the assistant's tool layer, not here. So this script:

  1. renders each corpus node to Notion-flavored markdown,
  2. hashes it and diffs against notion-registry.json,
  3. emits dist/notion-plan.json saying exactly which pages to CREATE and which
     to UPDATE — and, critically, which to SKIP.

The assistant then executes that plan through the MCP tools and calls
`--record` to write the returned page IDs back into the registry.

THE REGISTRY IS THE WHOLE POINT. Without a node-id -> page-id map, the second
sync run creates a parallel universe of duplicate pages and there is no way
back. Never delete notion-registry.json. Never sync without consulting it.

Usage:
  python3 generators/gen_notion.py --plan
  python3 generators/gen_notion.py --plan --only azure
  python3 generators/gen_notion.py --record <node_id> <page_id> [--url URL]
  python3 generators/gen_notion.py --status
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("pyyaml required: pip3 install pyyaml")

REPO = Path(__file__).resolve().parent.parent
CORPUS = REPO / "corpus"
DIST = REPO / "dist"
REGISTRY = REPO / "generators" / "notion-registry.json"

TIER_BADGE = {
    "deployed": "🟢 **deployed** — executed against a real account",
    "planned": "🔵 **planned** — plan/what-if/changeset run against real credentials",
    "validated": "🟡 **validated** — compiler/linter passed locally, not executed",
    "schema-reviewed": "🟠 **schema-reviewed** — written to current schema, never executed",
    "cited": "⚪ **cited** — reproduced from vendor documentation",
}

LANG = {
    "bicep": "bicep", "arm-json": "json", "arm-ui": "json", "azure-policy": "json",
    "azure-cli": "bash", "powershell": "powershell", "az-deployment-script": "bash",
    "cloudformation": "yaml", "cfn-stackset": "bash", "cfn-changeset": "bash",
    "aws-cli": "bash", "cdk": "typescript", "sam": "yaml",
    "terraform": "hcl", "opentofu": "hcl", "pulumi": "typescript", "ansible": "yaml",
    "gcloud-cli": "bash", "deployment-manager": "yaml",
    "oci-cli": "bash", "oci-resource-manager": "hcl",
    "python": "python", "bash": "bash", "github-actions": "yaml",
}


def load_registry() -> dict:
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text())
    return {"version": 1, "hub_page_id": None, "database_id": None,
            "data_source_url": None, "nodes": {}}


def save_registry(reg: dict) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(reg, indent=2, sort_keys=True) + "\n")


def content_hash(md: str) -> str:
    return hashlib.sha256(md.encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- render


# A Notion page is delivered in ~100-block chunks through the MCP connector, so a page
# that inlines a 600-line Bicep file AND its compiled ARM JSON is unusable — the first
# render came out at 162 KB. Large artifacts are excerpted and linked instead. The full
# file always lives in the repo; the page exists to explain it, not to be it.
INLINE_MAX = 4000          # characters
EXCERPT_LINES = 28


def _excerpt(text: str, path: str) -> str:
    """Head of a file, cut at a blank line so it does not end mid-statement."""
    lines = text.splitlines()
    cut = EXCERPT_LINES
    for i in range(min(EXCERPT_LINES + 12, len(lines)) - 1, EXCERPT_LINES - 1, -1):
        if not lines[i].strip():
            cut = i
            break
    head = "\n".join(lines[:cut]).rstrip()
    return f"{head}\n\n# ... {len(lines) - cut} more lines — full file: {path}"


def _artifact_body(a: dict) -> tuple[str, str | None]:
    """Return (code body, note). The note explains any truncation."""
    if a.get("inline"):
        return a["inline"].rstrip(), None

    for key, base in (("path", REPO), ("external_path", None)):
        p = a.get(key)
        if not p:
            continue
        fp = (base / p) if base else Path(p)
        try:
            text = fp.read_text().rstrip()
        except OSError:
            return f"<!-- artifact file not readable at generation time: {p} -->", None

        if len(text) <= INLINE_MAX:
            return text, None
        return (_excerpt(text, p),
                f"*Excerpt — the full artifact is {len(text):,} characters "
                f"({len(text.splitlines()):,} lines) and lives at `{p}`. "
                f"Deploy from the file, not from this page.*")

    return "<!-- no inline content and no path -->", None


def render(node: dict) -> str:
    o: list[str] = []
    a = o.append

    a(f"> {TIER_BADGE.get(node.get('provenance', ''), node.get('provenance', ''))}")
    a("")
    a(node["summary"])
    a("")

    # At-a-glance
    a("## At a glance")
    a("")
    a("| | |")
    a("|---|---|")
    a(f"| **Cloud** | {node['cloud'].upper()} |")
    a(f"| **Service** | {node['service']} |")
    a(f"| **Transport** | `{node['transport']}` |")
    a(f"| **Direction** | {node['direction']} |")
    if node.get("scopes"):
        a(f"| **Deploys at** | {', '.join(f'`{s}`' for s in node['scopes'])} |")
    fut = node.get("covers_future_accounts")
    if fut is not None:
        a(f"| **Covers future accounts** | {'✅ yes' if fut else '❌ no'}"
          f"{' — ' + node['mechanism_note'] if node.get('mechanism_note') else ''} |")
    a(f"| **Status** | {node['status']} |")
    if node.get("abstract_integration", {}).get("id"):
        ai = node["abstract_integration"]
        a(f"| **Abstract integration** | `{ai['id']}`"
          f"{' (' + ai['mode'] + ')' if ai.get('mode') else ''} |")
    kinds = ", ".join(f"`{x['kind']}`" for x in node.get("artifacts", []))
    a(f"| **Available as** | {kinds} |")
    a("")

    if node.get("when_to_use"):
        a("### When to use this path")
        a("")
        a(node["when_to_use"])
        a("")
    if node.get("when_not_to_use"):
        a("### When NOT to use it")
        a("")
        a(node["when_not_to_use"])
        a("")

    if node.get("alternatives_rejected"):
        a("### Options considered and rejected")
        a("")
        a("| Option | Why not |")
        a("|---|---|")
        for alt in node["alternatives_rejected"]:
            a(f"| {alt['option']} | {alt['why_not']} |")
        a("")

    # Decision tree — the IP
    if node.get("decision"):
        a("## Decide before you build")
        a("")
        a("Answer these first. Every one of them changes what you deploy, and each is a "
          "question a specific human has to answer — identify that person before the call, "
          "not during it.")
        a("")
        for q in node["decision"]:
            a(f"### {q['question']}")
            a("")
            if q.get("ask_who"):
                a(f"**Who holds this answer:** {q['ask_who']}")
                a("")
            a(f"*Why it matters:* {q['why_it_matters']}")
            a("")
            for opt in q["options"]:
                tail = f" → `{opt['leads_to']}`"
                note = f" — {opt['note']}" if opt.get("note") else ""
                a(f"- **{opt['value']}**{tail}{note}")
            a("")

    # Prereqs
    pr = node.get("prereqs", {})
    a("## Prerequisites")
    a("")
    if pr.get("identity"):
        a("### Permissions — and the scope they are needed at")
        a("")
        a("> The single most common reason an onboarding stalls is a scope mismatch: the "
          "person driving has rights on a project or resource group, but the action needs "
          "rights at the organization, tenant or management-group level. Check this first.")
        a("")
        a("| Principal | Role / permission | At scope | Why | Least-privilege alternative |")
        a("|---|---|---|---|---|")
        for i in pr["identity"]:
            a(f"| {i['principal']} | `{i['role']}` | `{i['scope']}` | {i['why']} | "
              f"{i.get('least_privilege_alternative', '—')} |")
        a("")
    for label, key in (("Resources that must exist", "resources"),
                       ("Settings that are OFF by default", "settings"),
                       ("Network", "network"),
                       ("Quotas and limits", "quotas_limits")):
        if pr.get(key):
            a(f"### {label}")
            a("")
            for x in pr[key]:
                a(f"- {x}")
            a("")
    if pr.get("lead_time"):
        a(f"> ⏱ **Lead time:** {pr['lead_time']}")
        a("")

    # Console
    if node.get("console_walkthrough"):
        a("## Console walkthrough")
        a("")
        a("For operators who will not touch a CLI. This is how most teams do it the first time.")
        a("")
        for s in node["console_walkthrough"]:
            a(f"**{s['step']}. {s['action']}**")
            a("")
            if s.get("where"):
                a(f"- *Where:* {s['where']}")
            if s.get("expected"):
                a(f"- *You should see:* {s['expected']}")
            if s.get("gotcha"):
                a(f"- ⚠️ *Gotcha:* {s['gotcha']}")
            a("")

    # Artifacts
    a("## Deploy it as code")
    a("")
    for art in node.get("artifacts", []):
        a(f"### {art['kind']}")
        a("")
        a(f"{TIER_BADGE.get(art['provenance'], art['provenance'])}")
        a("")
        if art.get("validation"):
            v = art["validation"]
            a(f"```text\n$ {v['command']}\n{v['result']}\n```")
            a(f"*Run {v['run_on']}"
              f"{' with ' + v['tool_version'] if v.get('tool_version') else ''}.*")
            a("")
        if art.get("scope"):
            a(f"*Deployment scope:* `{art['scope']}`")
            a("")
        if art.get("destructive_risk"):
            a(f"> ⚠️ **Overwrite risk:** {art['destructive_risk']}")
            a("")
        body, trunc = _artifact_body(art)
        if trunc:
            a(trunc)
            a("")
        a(f"```{LANG.get(art['kind'], 'text')}")
        a(body)
        a("```")
        a("")
        if art.get("note"):
            a(art["note"])
            a("")

    if node.get("delivery_surfaces"):
        a("### Delivery surfaces")
        a("")
        a("How the artifact above gets *delivered* — a separate axis from how it is authored. "
          "Orchestrators run Terraform or CloudFormation; they do not replace them.")
        a("")
        a(", ".join(f"`{s}`" for s in node["delivery_surfaces"]))
        a("")

    # Verify
    a("## Verify it works")
    a("")
    a("In this order. Each check isolates one layer, so a failure tells you *where* the break is.")
    a("")
    for i, v in enumerate(node.get("verification", []), 1):
        a(f"**{i}. {v['check']}** *({v['where']})*")
        a("")
        if v.get("command"):
            a(f"```bash\n{v['command']}\n```")
        a(f"- ✅ Healthy: {v['healthy']}")
        if v.get("unhealthy_means"):
            a(f"- ❌ If not: {v['unhealthy_means']}")
        a("")

    # Troubleshooting
    if node.get("troubleshooting"):
        a("## Troubleshooting")
        a("")
        silent = [t for t in node["troubleshooting"] if t.get("silent")]
        if silent:
            a("> 🔇 **Silent failures first.** These produce no error at all — just zero events. "
              "They are the expensive ones because everyone assumes the pipeline is fine.")
            a("")
        for t in node["troubleshooting"]:
            mark = "🔇 " if t.get("silent") else ""
            a(f"### {mark}{t['symptom']}")
            a("")
            a(f"- **Likely cause:** {t['likely_cause']}")
            a(f"- **Check:** {t['check']}")
            a(f"- **Fix:** {t['fix']}")
            if t.get("seen_on"):
                a(f"- *Observed: {t['seen_on']}*")
            a("")

    # Cost
    c = node.get("cost") or {}
    if c:
        a("## Cost")
        a("")
        if c.get("drivers"):
            a("| Driver | Charged on | Whose bill | Note |")
            a("|---|---|---|---|")
            for d in c["drivers"]:
                a(f"| {d['driver']} | {d['charged_on']} | {d['side']} | {d.get('note', '—')} |")
            a("")
        if c.get("surprise_line"):
            a(f"> 💸 **The line nobody budgets for:** {c['surprise_line']}")
            a("")
        if c.get("volume_shape"):
            a(f"*Volume shape:* {c['volume_shape']}")
            a("")
        if c.get("savings"):
            a("**Savings this path creates:**")
            a("")
            for s in c["savings"]:
                a(f"- {s}")
            a("")

    # Detections
    if node.get("detections_unlocked"):
        a("## What this unlocks for the SOC")
        a("")
        a("| Detection | ACS fields | MITRE |")
        a("|---|---|---|")
        for d in node["detections_unlocked"]:
            a(f"| {d['detection']} | "
              f"{', '.join(f'`{f}`' for f in d.get('acs_fields', [])) or '—'} | "
              f"{', '.join(d.get('mitre', [])) or '—'} |")
        a("")

    # Reviews
    rv = node.get("reviews") or {}
    if any(rv.values()):
        a("## Review")
        a("")
        for key, label in (("cloud_architect", "Cloud architect"),
                           ("devops", "DevOps / platform"),
                           ("security_iam", "Security / IAM"),
                           ("finops", "FinOps"),
                           ("soc", "SOC / detection")):
            if rv.get(key):
                a(f"**{label}** — {rv[key]}")
                a("")

    # FAQ
    if node.get("faq"):
        a("## FAQ")
        a("")
        for f in node["faq"]:
            a(f"**{f['q']}**")
            a("")
            a(f['a'])
            if f.get("asked_by"):
                a(f"")
                a(f"*Asked by: {f['asked_by']}*")
            a("")

    # References
    a("## References")
    a("")
    a("| Source | Tier | Supports | Retrieved |")
    a("|---|---|---|---|")
    for r in node.get("references", []):
        a(f"| [{r['title']}]({r['url']}) | {r['tier']} | {r.get('supports', '—')} | "
          f"{r.get('retrieved', '—')} |")
    a("")

    a("---")
    a("")
    a(f"*Generated from `corpus/{node['cloud']}/{node['id']}.yml`. "
      f"Do not edit this page directly — edit the corpus and re-sync.*")
    if node.get("last_reviewed"):
        a(f"*Last reviewed {node['last_reviewed']}.*")

    return "\n".join(o)


def properties(node: dict) -> dict:
    """Database properties for the node's row."""
    return {
        "Name": node["title"],
        "Node ID": node["id"],
        "Cloud": node["cloud"].upper(),
        "Service": node["service"],
        "Transport": node["transport"],
        "Direction": node["direction"],
        "Status": node["status"],
        "Provenance": node["provenance"],
        "Covers future accounts": "Yes" if node.get("covers_future_accounts") else "No",
        "IaC": [a["kind"] for a in node.get("artifacts", [])],
        "Scopes": node.get("scopes", []),
    }


# --------------------------------------------------------------------------- commands


def cmd_plan(only: str | None) -> int:
    reg = load_registry()
    paths = sorted(p for p in CORPUS.rglob("*.yml") if "_schema" not in p.parts)
    if only:
        paths = [p for p in paths if f"/{only}/" in str(p)]
    if not paths:
        print("no corpus nodes to plan")
        return 0

    plan = {"generated": date.today().isoformat(),
            "hub_page_id": reg.get("hub_page_id"),
            "data_source_url": reg.get("data_source_url"),
            "actions": []}

    for p in paths:
        node = yaml.safe_load(p.read_text())
        nid = node["id"]
        md = render(node)
        h = content_hash(md)
        known = reg["nodes"].get(nid)

        if not known:
            action = "create"
        elif known.get("hash") != h:
            action = "update"
        else:
            action = "skip"

        plan["actions"].append({
            "node_id": nid,
            "action": action,
            "page_id": (known or {}).get("page_id"),
            "title": node["title"],
            "hash": h,
            "previous_hash": (known or {}).get("hash"),
            "properties": properties(node),
            "supersedes_notion": node.get("supersedes_notion", []),
            "merges_notion": node.get("merges_notion", []),
            "content": md,
        })

    DIST.mkdir(parents=True, exist_ok=True)
    out = DIST / "notion-plan.json"
    out.write_text(json.dumps(plan, indent=2) + "\n")

    counts: dict[str, int] = {}
    for a in plan["actions"]:
        counts[a["action"]] = counts.get(a["action"], 0) + 1
    print(f"wrote {out}")
    for k in ("create", "update", "skip"):
        if counts.get(k):
            print(f"  {k:7}: {counts[k]}")
    for a in plan["actions"]:
        if a["action"] != "skip":
            print(f"  {a['action']:7} {a['node_id']}  ({a['title']})")
    return 0


def cmd_record(node_id: str, page_id: str, url: str | None) -> int:
    reg = load_registry()
    plan_path = DIST / "notion-plan.json"
    h = None
    if plan_path.exists():
        for a in json.loads(plan_path.read_text())["actions"]:
            if a["node_id"] == node_id:
                h = a["hash"]
                break
    if h is None:
        print(f"warn: {node_id} not in the current plan; recording without a hash. "
              f"Re-run --plan before the next sync.")
    reg["nodes"][node_id] = {"page_id": page_id, "url": url, "hash": h,
                             "synced": date.today().isoformat()}
    save_registry(reg)
    print(f"recorded {node_id} -> {page_id}")
    return 0


def cmd_status() -> int:
    reg = load_registry()
    print(f"hub page   : {reg.get('hub_page_id') or '(not created)'}")
    print(f"database   : {reg.get('database_id') or '(not created)'}")
    print(f"data source: {reg.get('data_source_url') or '(not created)'}")
    print(f"synced nodes: {len(reg['nodes'])}")
    for nid, v in sorted(reg["nodes"].items()):
        print(f"  {nid:44} {v['page_id']}  synced {v.get('synced')}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--only", help="restrict to one cloud directory, e.g. azure")
    ap.add_argument("--record", nargs=2, metavar=("NODE_ID", "PAGE_ID"))
    ap.add_argument("--url")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    if args.plan:
        return cmd_plan(args.only)
    if args.record:
        return cmd_record(args.record[0], args.record[1], args.url)
    if args.status:
        return cmd_status()
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
