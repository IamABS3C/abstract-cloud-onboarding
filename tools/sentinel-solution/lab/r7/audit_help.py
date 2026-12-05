#!/usr/bin/env python3
"""Inventory every customer-visible string of Abstract Security for Microsoft Sentinel and score its help text.

    python tools/sentinel-solution/lab/r7/audit_help.py [--ref <git ref>] [--out <evidence file>]

Reads the generated files (the ones a customer sees) and finds, for each string, the generator source file and line it
comes from, by searching the sources for the string's longest plain run of words. Each help string (tooltip, info box,
parameter description, piece and content description) is scored on four questions, by wording markers:

  does       says what the option does (a sentence of at least 6 words that is not only a label)
  changed    says what happens when it is changed or turned off
  recommend  gives a recommended value AND a reason for it
  plain      no field labels ("What:", "When:", "Consequence:", "Portal:"), none of the words this project does not use,
             (only, first, best, lane, catch-all, data plane, seamless, robust, leverage, empower, by far, and the other pipeline
             vendors' names), sentences of 25 words or fewer on average

The scores are heuristics over wording, recorded as such: a "yes" means the marker is there, not that the sentence is
good. Labels, option labels and validation messages are inventoried but not scored.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SOL = "templates/azure/azure-destination-sentinel-solution"
PIECES = "templates/azure/_pieces/azure-destination-sentinel-solution"
SOURCES = ["tools/sentinel-solution/form/build_forms.py", "tools/sentinel-solution/form/help_text.py", f"{SOL}/main.bicep", f"{SOL}/family-dcr.bicep",
           f"{SOL}/abstract-destination.bicep", f"{SOL}/app-script.bicep", f"{SOL}/content-hub.bicep",
           f"{SOL}/playbook-grants.bicep", f"{SOL}/playbook-connections.bicep", f"{SOL}/template.yml",
           "templates/azure/azure-destination-sentinel/main.bicep",
           "tools/sentinel-solution/pieces/build_pieces.py", "tools/sentinel-solution/build_content.py",
           "tools/sentinel-solution/playbooks/build_playbooks.py", "tools/sentinel-solution/content/workbooks/suite.py",
           "tools/sentinel-solution/content/workbooks/hub.py",
           "templates/azure/azure-destination-sentinel-content-pack/mainTemplate.json",
           f"{SOL}/content/native-vendors.json", f"{SOL}/content/native-lanes.generated.json",
           "tools/sentinel-solution/lanes/src/lanes.yml", "tools/sentinel-solution/lanes/build_lanes.py"]
BANNED = re.compile(r"(?<![\w-])(lanes?|catch-all|data plane|only|first|best|by far|seamless(ly)?|robust|leverag\w*|empower\w*)(?![\w-])", re.I)
# The other pipeline vendors, the list cli/build_cli.py checks the installer text against (read, not copied, when importable).
try:
    _src = (REPO / "tools/sentinel-solution/cli/build_cli.py").read_text()
    OTHER_VENDORS = re.compile(re.search(r'OTHER_VENDORS = re.compile\(r"(.*?)", re.I\)', _src).group(1), re.I)
except Exception:  # pragma: no cover
    OTHER_VENDORS = re.compile(r"\b(Cribl|Splunk|Datadog|Elastic|Logstash|Fluentd|Fluent Bit|Sumo Logic|Edge Delta|Observo|Tenzir|Vector\.dev)\b", re.I)
LABELS = re.compile(r"\b(What|When|Consequence|Portal|Find):\s")
CHANGED = re.compile(r"\b(if you (change|turn|clear|untick|leave|choose|pick|set)|turn(ed|ing)? (it )?off|off,|when (it is )?(off|cleared|changed)|"
                     r"changing|cleared|unticked|replaces?|removes?|is not removed|stays?|keeps?|leaves?|stops?|"
                     r"is deleted|later|rerun|re-run|again)\b", re.I)
RECOMMEND = re.compile(r"\b(recommend\w*|keep (the|it|this)|leave (it|this|the)|use the default|default is|we suggest|suggested)\b", re.I)
WHY = re.compile(r"\b(because|so that|so the|so you|so it|so a|since|as it|which means|to avoid|to keep)\b", re.I)


def git_show(ref, path):
    return subprocess.run(["git", "-C", str(REPO), "show", f"{ref}:{path}"], capture_output=True, check=True).stdout.decode()


def read(ref, path):
    return git_show(ref, path) if ref else (REPO / path).read_text()


def strings_of(doc, file, kind_map):
    """(file, kind, key, text) for every visible string of a form or template."""
    out = []

    def walk(x, name=""):
        if isinstance(x, dict):
            n = x.get("name") if isinstance(x.get("name"), str) else name
            for k, kind in kind_map.items():
                v = x.get(k)
                if isinstance(v, str) and v and not v.startswith("[") and len(v) > 2:
                    out.append((file, kind, n, v))
            if isinstance(x.get("validations"), list):
                for v in x["validations"]:
                    if isinstance(v, dict) and isinstance(v.get("message"), str):
                        out.append((file, "validation", n, v["message"]))
            for k, v in x.items():
                if k != "outputs":
                    walk(v, n)
        elif isinstance(x, list):
            for v in x:
                walk(v, name)
    walk(doc)
    return out


def template_descriptions(doc, file):
    out = []
    for n, p in (doc.get("parameters") or {}).items():
        d = (p.get("metadata") or {}).get("description")
        if d:
            out.append((file, "parameter description", n, d))
    for n, p in (doc.get("outputs") or {}).items():
        d = (p.get("metadata") or {}).get("description")
        if d:
            out.append((file, "output description", n, d))
    return out


def content_descriptions(doc, file):
    """Descriptions inside content.json: package, templates, rules, hunting, workbooks, playbooks, connector page."""
    out = []

    def walk(x, ctx=""):
        if isinstance(x, dict):
            t = x.get("type", "") if isinstance(x.get("type"), str) else ""
            props = x.get("properties") if isinstance(x.get("properties"), dict) else {}
            name = props.get("displayName") or props.get("title") or x.get("name") or ctx
            if t:
                for k in ("description", "descriptionMarkdown"):
                    v = props.get(k)
                    if isinstance(v, str) and v and not v.startswith("["):
                        out.append((file, f"{t.rsplit('/', 1)[-1]} {k}", str(name)[:80], v))
            ui = props.get("connectorUiConfig")
            if isinstance(ui, dict):
                for k in ("descriptionMarkdown", "title"):
                    if isinstance(ui.get(k), str):
                        out.append((file, f"connector {k}", "AbstractSecurityConnector", ui[k]))
                for step in ui.get("instructionSteps") or []:
                    for k in ("title", "description"):
                        if isinstance(step.get(k), str):
                            out.append((file, f"connector step {k}", "AbstractSecurityConnector", step[k]))
            for v in x.values():
                walk(v, str(name))
        elif isinstance(x, list):
            for v in x:
                walk(v, ctx)
    walk(doc)
    return out


def locate(text, sources):
    """Generator source file and line of a string: the longest plain run of 5+ words found in a source."""
    plain = re.sub(r"\s+", " ", re.sub(r"[`*_<>\\]", " ", text))
    runs = sorted(re.findall(r"[A-Za-z][A-Za-z ,'()-]{25,}", plain), key=len, reverse=True)
    for run in runs[:4]:
        probe = run.strip()[:60]
        for f, body in sources.items():
            i = body.find(probe)
            if i >= 0:
                return f"{f}:{body.count(chr(10), 0, i) + 1}"
        probe = probe[:35]
        for f, body in sources.items():
            i = body.find(probe)
            if i >= 0:
                return f"{f}:{body.count(chr(10), 0, i) + 1}"
    return None


def score(text):
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    avg = sum(len(s.split()) for s in sentences) / max(1, len(sentences))
    words = len(text.split())
    return {"does": words >= 6, "changed": bool(CHANGED.search(text)),
            "recommend": bool(RECOMMEND.search(text)) and bool(WHY.search(text)),
            "plain": not LABELS.search(text) and not BANNED.search(text) and not OTHER_VENDORS.search(text) and avg <= 25,
            "labels": bool(LABELS.search(text)),
            "banned": sorted({m.group(0).lower() for m in BANNED.finditer(text)} | {m.group(0) for m in OTHER_VENDORS.finditer(text)}),
            "avg_sentence_words": round(avg, 1)}


SCORED = {"tooltip", "infobox", "textblock", "parameter description", "piece what", "piece needs", "description"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    kind_map = {"toolTip": "tooltip", "label": "label", "placeholder": "placeholder", "description": "option description"}
    rows = []
    cuid = json.loads(read(a.ref, f"{SOL}/createUiDefinition.json"))
    rows += strings_of(cuid, f"{SOL}/createUiDefinition.json", kind_map)
    # info boxes and text blocks keep their text under options.text
    def boxes(doc, file):
        out = []
        def walk(x):
            if isinstance(x, dict):
                if x.get("type") in ("Microsoft.Common.InfoBox", "Microsoft.Common.TextBlock"):
                    t = (x.get("options") or {}).get("text")
                    if isinstance(t, str) and not t.startswith("["):
                        out.append((file, "infobox" if x["type"].endswith("InfoBox") else "textblock", x.get("name"), t))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(doc)
        return out
    rows += boxes(cuid, f"{SOL}/createUiDefinition.json")
    tpl = json.loads(read(a.ref, f"{SOL}/azuredeploy.json"))
    rows += template_descriptions(tpl, f"{SOL}/azuredeploy.json")
    content = json.loads(read(a.ref, f"{SOL}/content/content.json"))
    rows += content_descriptions(content, f"{SOL}/content/content.json")
    cat = json.loads(read(a.ref, f"{PIECES}/catalog.json"))
    for p in cat["pieces"]:
        rows.append((f"{PIECES}/catalog.json", "piece what", p["id"], p.get("what", "")))
        rows.append((f"{PIECES}/catalog.json", "piece needs", p["id"], p.get("needs", "")))
    # each piece's own form and template descriptions
    piece_rows = 0
    for p in cat["pieces"]:
        try:
            f = json.loads(read(a.ref, f"templates/azure/{p['form']}"))
            t = json.loads(read(a.ref, f"templates/azure/{p['template']}"))
        except Exception:
            continue
        r = strings_of(f, p["form"], {"toolTip": "tooltip"}) + boxes(f, p["form"]) + template_descriptions(t, p["template"])
        piece_rows += len(r)
        rows += r
    sources = {}
    for s in SOURCES:
        try:
            sources[s] = read(a.ref, s)
        except Exception:
            pass
    seen, items = set(), []
    for file, kind, key, text in rows:
        sig = (kind, text)
        if sig in seen:
            continue
        seen.add(sig)
        item = {"file": file, "kind": kind, "key": key, "text": text, "source": locate(text, sources)}
        if kind in SCORED or kind.endswith("description"):
            item["score"] = score(text)
        items.append(item)
    scored = [i for i in items if "score" in i]
    summary = {"ref": a.ref or "working tree", "strings": len(items), "scored_help_strings": len(scored),
               "by_kind": {}, "source_found": sum(1 for i in items if i["source"]),
               "scores": {k: sum(1 for i in scored if i["score"][k]) for k in ("does", "changed", "recommend", "plain")},
               "with_field_labels": sum(1 for i in scored if i["score"]["labels"]),
               "with_banned_words": sum(1 for i in scored if i["score"]["banned"]),
               "all_four": sum(1 for i in scored if all(i["score"][k] for k in ("does", "changed", "recommend", "plain")))}
    for i in items:
        summary["by_kind"][i["kind"]] = summary["by_kind"].get(i["kind"], 0) + 1
    doc = {"what": "Inventory and heuristic score of every customer-visible string (tools/sentinel-solution/lab/r7/audit_help.py)",
           "summary": summary, "items": items}
    if a.out:
        Path(a.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
