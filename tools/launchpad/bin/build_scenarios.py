#!/usr/bin/env python3
"""
build_scenarios.py — the scenario contract (critic build-order item 0 + 1).

    python3 bin/build_scenarios.py            # migrate + validate -> data/scenarios.json
    python3 bin/build_scenarios.py --check    # validate only, exit 1 on any error

Takes the researched catalog (panel/expansion/scenario-catalog.json) and emits the
runtime contract the app consumes. This is the single schema F1/F2/F9/F10 all
resolve into: one record type that the browser, the generators and the diagram
engine each read, so there is exactly one source of truth.

What it ADDS over the raw catalog (each one a named critic finding):
  F10  generators{}   — per-format status: "shipped" | "planned" | "manual" | "na",
                        derived from what launchpad.py can ACTUALLY generate today,
                        never from the catalog's aspirational `generates` list.
  F11  blockedBy      — why a format is absent, when the scenario itself forbids it.
  F9   parameters[]   — normalised: options[] on every enum, default, showIf, emit.
  F1   diagramSpec    — layer/mark/hop/bindsTo so a diagram can argue, not decorate.
  F6   event_types + lifecycle awareness flags on every S3-family scenario.

Stdlib only. Validation is hand-rolled (no jsonschema dependency).
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, "panel", "expansion", "scenario-catalog.json")
OUT = os.path.join(HERE, "data", "scenarios.json")

# ── controlled vocabularies (validation fails on anything outside these) ──────
CATEGORIES = {"core-s3", "aws-service", "multi-account", "routing", "transform",
              "not-in-s3", "operations", "destination"}
DIFFICULTY = {"starter", "standard", "advanced", "expert"}
PERSONAS = {"devops", "security"}
FORMATS = ["cfn", "tf", "cli", "ansible", "gha"]
GEN_STATUS = {"shipped", "planned", "manual", "na"}
PARAM_TYPES = {"string", "number", "boolean", "enum", "list", "json", "arn", "prefix"}
# Every type below has a rendering rule in the diagram engine. Adding a type here
# without one is the F1 failure — validation is what stops that happening silently.
NODE_TYPES = {"bucket", "queue", "topic", "bus", "stream", "loggroup", "function",
              "key", "role", "abstract", "external", "dlq", "producer"}
BOUNDARY_TYPES = {"account", "trust-boundary", "region", "org"}
MARKS = {"break", "ghost", "blindspot", "gate", None}
LAYERS = {"flow", "security", "failure"}

# ── which scenarios the CURRENT code can really generate (F10) ───────────────
# Keyed by the launchpad.py generator that serves them. Everything else is
# honestly marked planned/manual rather than claimed.
SHIPPED_BY_SCENARIO = {
    # Verified against launchpad.py's gen_cfn/gen_tf/gen_cli/gen_ansible/gen_gha
    # scenario keys. A scenario is "shipped" only if a generator maps to it TODAY.
    "s3-new-bucket-allinone":       ["cfn", "tf", "cli", "ansible", "gha"],   # s3-new
    "s3-existing-direct":           ["cfn", "tf", "cli", "ansible", "gha"],   # s3-existing
    "multisource-one-bucket":       ["cfn", "tf", "cli", "ansible", "gha"],   # multisource/direct
    "sns-fanout":                   ["cfn", "tf", "cli", "ansible", "gha"],   # multisource/sns
    "eventbridge-input-transformer":["cfn", "tf", "cli", "ansible", "gha"],   # multisource/eventbridge
    "cloudwatch-logs-api-pull":     ["cfn", "tf", "cli", "ansible", "gha"],   # cloudwatch-logs
    "cloudwatch-metrics":           ["cfn", "tf", "cli", "ansible", "gha"],   # cloudwatch-metrics
    "kinesis-native-stream":        ["cfn", "tf", "cli", "ansible", "gha"],   # kinesis
    "existing-sqs-source":          ["cfn", "tf", "cli", "ansible", "gha"],   # sqs
    # These reuse the s3_sqs_role generators unchanged — only the prefix/integration
    # differ, which are parameters, not code. Marked shipped because the generated
    # artefact is correct for them today.
    "cloudtrail-single-account":    ["cfn", "tf", "cli", "ansible", "gha"],
    "guardduty-s3-export":          ["cfn", "tf", "cli", "ansible", "gha"],
    "vpc-flow-logs-s3":             ["cfn", "tf", "cli", "ansible", "gha"],
    "alb-access-logs":              ["cfn", "tf", "cli", "ansible", "gha"],
    "waf-logs":                     ["cfn", "tf", "cli", "ansible", "gha"],
    "route53-resolver-query-logs":  ["cfn", "tf", "cli", "ansible", "gha"],
    "cloudfront-logs":              ["cfn", "tf", "cli", "ansible", "gha"],
    "s3-server-access-logs":        ["cfn", "tf", "cli", "ansible", "gha"],
    "generic-s3-custom-parser":     ["cfn", "tf", "cli", "ansible", "gha"],
    "network-firewall-logs":        ["cfn", "tf", "cli", "ansible", "gha"],
    "aws-config-generic":           ["cfn", "tf", "cli", "ansible", "gha"],
    "dlq-retrofit-and-alarms":      ["cfn", "tf"],
    "notification-merge-retrofit":  ["cli"],
}
# Formats a scenario must NOT claim, with the reason (F11).
FORBIDDEN = {
    "notification-merge-retrofit": {
        "tf": "aws_s3_bucket_notification is authoritative for the whole bucket — a "
              "Terraform apply would delete every rule it does not know about. Use the "
              "read-merge-write CLI script, or hand the owning team an HCL block for THEIR stack.",
    },
    "elb-type-separation": {
        "cfn": "This scenario emits a reconfiguration plan, not infrastructure — the change "
               "is made on the load balancers, not in a stack.",
        "tf": "Same — it is a plan, not IaC.",
        "cli": "Same — it is a plan, not IaC.",
    },
}

S3_FAMILY_HINT = re.compile(r"s3|cloudtrail|guardduty|vpc|waf|route53|cloudfront|alb|nlb|elb|access-log", re.I)


def normalise_param(p, scen_id):
    """F9 — a generator must be able to be written from this, mechanically."""
    q = dict(p)
    q.setdefault("required", False)
    t = q.get("type", "string")
    # Infer a tighter type than "string" where the key makes it unambiguous.
    key = q.get("key", "")
    if t == "string":
        if key.endswith("_arn") or key == "role_arn":
            t = "arn"
        elif key in ("prefix", "s3_prefix") or key.endswith("_prefix"):
            t = "prefix"
    q["type"] = t
    # Every enum must carry its options, or the UI can only render a free-text box.
    if t == "enum" and not q.get("options"):
        guess = re.findall(r"`([^`]+)`", q.get("help", "")) or \
                re.findall(r"\b(json|nd|parquet|conj)\b", q.get("help", ""))
        q["options"] = sorted(set(guess)) if guess else []
        if not q["options"]:
            q["_warn"] = "enum with no options — UI must fall back to free text"
    # emit: which generated artefact consumes this value. Default = all of them.
    q.setdefault("emit", ["cfn", "tf", "cli", "ansible"])
    return q


def build_generators(s):
    """F10 — status per format, grounded in what the code actually does."""
    sid = s["id"]
    shipped = set(SHIPPED_BY_SCENARIO.get(sid, []))
    forbidden = FORBIDDEN.get(sid, {})
    claimed = set(s.get("generates") or [])
    out = {}
    for f in FORMATS:
        if f in forbidden:
            out[f] = {"status": "na", "blockedBy": forbidden[f]}
        elif f in shipped:
            out[f] = {"status": "shipped"}
        elif f in claimed:
            out[f] = {"status": "planned",
                      "blockedBy": "Catalog specifies it; no generator in launchpad.py yet."}
        else:
            out[f] = {"status": "na"}
    return out


def enrich_diagram(spec, params):
    """F1 — add the semantics that let a diagram argue instead of decorate."""
    if not isinstance(spec, dict):
        return spec
    param_keys = {p.get("key") for p in params}
    nodes = spec.get("nodes") or []
    for n in nodes:
        n.setdefault("layer", "security" if n.get("type") in ("key", "role") else "flow")
        # bindsTo: the parameter whose literal value should label this node.
        for cand in (n.get("id"), n.get("type")):
            for k in ("bucket", "queue_url", "sqs_url", "stream_name", "log_group_name",
                      "topic_arn", "role_arn"):
                if cand and cand in k and k in param_keys:
                    n.setdefault("bindsTo", k)
    for i, f in enumerate(spec.get("flows") or []):
        f.setdefault("hop", i)                    # drives trace order + packet stagger
        f.setdefault("layer", "flow")
        f.setdefault("mark", None)                # break | ghost | blindspot | gate
    for b in spec.get("boundaries") or []:
        b.setdefault("type", "account")
    return spec


def migrate(cat):
    out = []
    for s in cat["scenarios"]:
        params = [normalise_param(p, s["id"]) for p in (s.get("parameters") or [])]
        is_s3 = bool(S3_FAMILY_HINT.search(s["id"] + " " + s.get("title", ""))) \
            and s.get("roleFamily") == "s3_sqs_role"
        if is_s3 and not any(p["key"] == "event_types" for p in params):
            # F6 — 42 of 43 silently assumed s3:ObjectCreated:*
            params.append({
                "key": "event_types", "label": "S3 event types", "type": "enum",
                "required": False, "default": "s3:ObjectCreated:*",
                "options": ["s3:ObjectCreated:*", "s3:ObjectCreated:Put",
                            "s3:ObjectCreated:CompleteMultipartUpload", "s3:*"],
                "help": "Leave at ObjectCreated:* unless you know why. An EXISTING notification "
                        "configured s3:* also delivers LifecycleTransition, ObjectRemoved, "
                        "ObjectRestore and ObjectTagging envelopes onto the same queue — none of "
                        "which parse, which reads as a parser bug.",
                "emit": ["cfn", "cli"],
            })
        rec = {
            "id": s["id"], "title": s["title"], "category": s["category"],
            "difficulty": s.get("difficulty", "standard"),
            "personas": s.get("personas", ["devops", "security"]),
            "whenToUse": s.get("whenToUse", ""),
            "awsResources": s.get("awsResources", []),
            "abstractIntegration": s.get("abstractIntegration", "none"),
            "roleFamily": s.get("roleFamily", "none"),
            "parameters": params,
            "generators": build_generators(s),
            "manualSteps": s.get("manualSteps", []),
            "failureModes": s.get("failureModes", []),
            "diagramSpec": enrich_diagram(s.get("diagramSpec") or {}, params),
            "relatedScenarios": s.get("relatedScenarios", []),
            "notes": s.get("notes", ""),
        }
        if is_s3:
            rec["lifecycleRisk"] = (
                "GetObject on an object already transitioned to Glacier Flexible Retrieval, "
                "Deep Archive or an Intelligent-Tiering archive tier returns InvalidObjectState "
                "and needs an async RestoreObject first. Every mature log archive transitions on "
                "a schedule, so consumption must outrun the lifecycle rule and any backfill older "
                "than the transition age will fail wholesale.")
        out.append(rec)
    return {"version": "1.0", "scenarioCount": len(out), "scenarios": out}


def validate(doc):
    errs, warns = [], []
    ids = set()
    for s in doc["scenarios"]:
        sid = s.get("id", "<no id>")
        if sid in ids:
            errs.append(f"{sid}: duplicate id")
        ids.add(sid)
        if s.get("category") not in CATEGORIES:
            errs.append(f"{sid}: category {s.get('category')!r} not in {sorted(CATEGORIES)}")
        if s.get("difficulty") not in DIFFICULTY:
            errs.append(f"{sid}: difficulty {s.get('difficulty')!r} invalid")
        for p in s.get("personas", []):
            if p not in PERSONAS:
                errs.append(f"{sid}: persona {p!r} invalid")
        for p in s.get("parameters", []):
            if not p.get("key"):
                errs.append(f"{sid}: parameter with no key")
            if p.get("type") not in PARAM_TYPES:
                errs.append(f"{sid}.{p.get('key')}: type {p.get('type')!r} invalid")
            if p.get("type") == "enum" and not p.get("options"):
                warns.append(f"{sid}.{p.get('key')}: enum with no options")
            for f in p.get("emit", []):
                if f not in FORMATS:
                    errs.append(f"{sid}.{p.get('key')}: emit target {f!r} invalid")
        g = s.get("generators", {})
        for f in FORMATS:
            if f not in g:
                errs.append(f"{sid}: generators missing {f}")
            elif g[f].get("status") not in GEN_STATUS:
                errs.append(f"{sid}: generators.{f}.status {g[f].get('status')!r} invalid")
            elif g[f].get("status") in ("planned", "na") and f in (s.get("generates") or []) \
                    and not g[f].get("blockedBy"):
                warns.append(f"{sid}: generators.{f} not shipped and no blockedBy reason")
        # diagram must be walkable without defensive code
        d = s.get("diagramSpec") or {}
        node_ids = {n.get("id") for n in d.get("nodes", [])}
        for n in d.get("nodes", []):
            if n.get("type") not in NODE_TYPES:
                errs.append(f"{sid}: node type {n.get('type')!r} has no rendering rule")
            if n.get("layer") not in LAYERS:
                errs.append(f"{sid}: node layer {n.get('layer')!r} invalid")
        for fl in d.get("flows", []):
            if fl.get("from") not in node_ids:
                errs.append(f"{sid}: flow from {fl.get('from')!r} — no such node")
            if fl.get("to") not in node_ids:
                errs.append(f"{sid}: flow to {fl.get('to')!r} — no such node")
            if fl.get("mark") not in MARKS:
                errs.append(f"{sid}: flow mark {fl.get('mark')!r} invalid")
        for b in d.get("boundaries", []):
            if b.get("type") not in BOUNDARY_TYPES:
                errs.append(f"{sid}: boundary type {b.get('type')!r} has no rendering rule")
        for r in s.get("relatedScenarios", []):
            if r not in ids and r not in {x["id"] for x in doc["scenarios"]}:
                warns.append(f"{sid}: relatedScenarios -> {r!r} does not exist")
        for fm in s.get("failureModes", []):
            missing = [k for k in ("symptom", "cause", "fix") if not fm.get(k)]
            if missing:
                errs.append(f"{sid}: failureMode missing {missing}")
    return errs, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate the existing output only")
    a = ap.parse_args()

    if a.check:
        if not os.path.isfile(OUT):
            sys.exit(f"{OUT} missing — run without --check first")
        doc = json.load(open(OUT))
    else:
        if not os.path.isfile(SRC):
            sys.exit(f"source catalog missing: {SRC}")
        doc = migrate(json.load(open(SRC)))

    errs, warns = validate(doc)
    for w in warns:
        print(f"  warn  {w}")
    for e in errs:
        print(f"  ERROR {e}")

    if errs:
        sys.exit(f"\n{len(errs)} error(s) — not written")

    if not a.check:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False)
            f.write("\n")
        shipped = sum(1 for s in doc["scenarios"]
                      if any(g["status"] == "shipped" for g in s["generators"].values()))
        print(f"\n  wrote {OUT}")
        print(f"  {doc['scenarioCount']} scenarios · {shipped} with a shipped generator "
              f"· {doc['scenarioCount'] - shipped} planned/manual")
        print(f"  {len(warns)} warning(s), 0 errors")
    else:
        print(f"\n  {doc['scenarioCount']} scenarios valid · {len(warns)} warning(s)")


if __name__ == "__main__":
    main()
