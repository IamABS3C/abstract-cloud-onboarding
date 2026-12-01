"""Guided setup: questions per cloud that lead to one ordered plan of existing templates.

tools/guides/<cloud>.yml is the single source for the app's /setup pages and the public repo's
docs/<cloud>/GUIDE.md. The gate here keeps a guide honest: every answer leads somewhere, every step
names a real template and real parameters, every value a step needs was given by an earlier one,
every plan runs check → … → verify → clean up, every template is reachable from some guide, and every
Google Cloud step links Google's own documentation for what it does (ids from the reviewed list in
tools/guides/references/google.json).
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

from . import references

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "guides" / "schema.json").read_text())
REQUIRED_STAGES = ("assess", "verify", "cleanup")
# Clouds whose every step must link Google's (or the vendor's) documentation. AWS and Azure come later.
DOCS_REQUIRED = {"gcp"}


class GuideError(Exception):
    pass


def validate(guide: dict) -> dict:
    errors = sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(guide), key=lambda e: list(e.path))
    if errors:
        raise GuideError("; ".join(f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in errors))
    return guide


def load(path: Path) -> dict:
    return validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_all(folder: Path) -> dict[str, dict]:
    return {g["cloud"]: g for g in (load(p) for p in sorted(folder.glob("*.yml")))}


def resolve(guide: dict, plan: dict) -> list[dict]:
    """The plan as it runs: the guide's shared opening steps, the plan's own, then the shared closing ones."""
    return [*guide.get("before", []), *plan["steps"], *guide.get("after", [])]


def step_templates(step: dict) -> list[str]:
    return ([step["template"]] if "template" in step else []) + step.get("choose_template", [])


def located_steps(guide: dict) -> list[tuple[str, dict]]:
    """Every step where it is written, once: the shared opening and closing steps, then each plan's own."""
    out = [(f"before step {i}", s) for i, s in enumerate(guide.get("before", []), 1)]
    for p in guide["plans"]:
        out += [(f"plan {p['id']} own step {i}", s) for i, s in enumerate(p["steps"], 1)]
    return out + [(f"after step {i}", s) for i, s in enumerate(guide.get("after", []), 1)]


def doc_problems(guide: dict, idx: dict[str, dict]) -> list[str]:
    out: list[str] = []
    for where, s in located_steps(guide):
        if guide["cloud"] in DOCS_REQUIRED and not s.get("docs"):
            out.append(f"{where} has no Google documentation (docs)")
        out += references.id_problems(s.get("docs", []), idx, where)
    return out


def with_doc_links(guide: dict, idx: dict[str, dict] | None = None) -> dict:
    """The guide as the app reads it: each step's docs ids replaced by [{title, url}]. A JSON round trip
    first, because a step repeated by YAML alias is one shared dict, and resolving it in place twice
    would try to resolve the links it already holds."""
    idx = references.index() if idx is None else idx
    out = json.loads(json.dumps(guide))
    for where, s in located_steps(out):
        if s.get("docs"):
            s["docs"] = references.resolve(s["docs"], idx, f"{out['cloud']} guide, {where}")
    return out


def _reach(guide: dict) -> tuple[set[str], set[str]]:
    """The questions and plans a reader can arrive at from the first question."""
    questions = {q["id"]: q for q in guide["questions"]}
    seen_q, seen_p, todo = set(), set(), [guide["start"]]
    while todo:
        target = todo.pop()
        if target.startswith("plan:"):
            seen_p.add(target[5:])
            continue
        if target in seen_q or target not in questions:
            continue
        seen_q.add(target)
        todo += [o["next"] for o in questions[target]["options"]]
    return seen_q, seen_p


def problems(guide: dict, templates: dict, refs: dict[str, dict] | None = None) -> list[str]:
    """Everything wrong with one guide, against that cloud's templates (id -> model.Template) and the
    reviewed documentation list (topic id -> entry; the shipped list unless given)."""
    out: list[str] = doc_problems(guide, references.index() if refs is None else refs)
    qids = {q["id"] for q in guide["questions"]}
    pids = {p["id"] for p in guide["plans"]}
    targets = qids | {f"plan:{p}" for p in pids}
    if guide["start"] not in qids:
        out.append(f"start names no question: {guide['start']}")
    for q in guide["questions"]:
        for o in q["options"]:
            if o["next"] not in targets:
                out.append(f"question {q['id']}, answer {o['label']!r}: next names no question or plan: {o['next']}")
    seen_q, seen_p = _reach(guide)
    out += [f"question {q} is never reached" for q in sorted(qids - seen_q)]
    out += [f"plan {p} is never reached" for p in sorted(pids - seen_p)]
    for plan in guide["plans"]:
        steps = resolve(guide, plan)
        stages = {s["stage"] for s in steps}
        out += [f"plan {plan['id']} has no {s} step" for s in REQUIRED_STAGES if s not in stages]
        given: set[str] = set()
        cleaned = False
        for i, s in enumerate(steps, 1):
            where = f"plan {plan['id']} step {i}"
            # Clean-up is the end of a plan: a step after it would run against what was just removed.
            if cleaned and s["stage"] != "cleanup":
                out.append(f"{where} ({s['stage']}) comes after a clean-up step")
            cleaned = cleaned or s["stage"] == "cleanup"
            for need in s.get("needs", []):
                if need not in given:
                    out.append(f"{where} needs {need}, which no earlier step gives")
            if s.get("optional") and not s.get("note"):
                out.append(f"{where} is optional but has no note saying when to skip it")
            given |= set(s.get("gives", []))
            for tid in step_templates(s):
                t = templates.get(tid)
                if t is None:
                    out.append(f"{where}: unknown template {tid}")
                    continue
                if t.raw.get("not_for_customers"):
                    out.append(f"{where}: {tid} is not for customers (not_for_customers), so no plan may deploy it")
                params = {p["name"]: p for p in t.raw["parameters"]}
                for name, value in (s.get("set") or {}).items():
                    if name not in params:
                        out.append(f"{where} sets {name}, which {tid} does not have")
                    elif params[name].get("allowed") and value not in params[name]["allowed"]:
                        out.append(f"{where} sets {name} to {value!r}, which {tid} does not allow "
                                   f"(allowed: {params[name]['allowed']})")
    for key in ("advanced", "not_collected"):
        for a in guide.get(key, []):
            if a["template"] not in templates:
                out.append(f"{key}: unknown template {a['template']}")
            elif templates[a["template"]].raw.get("not_for_customers"):
                out.append(f"{key}: {a['template']} is not for customers (not_for_customers), so no guide may list it")
    planned = {tid for plan in guide.get("plans", []) for s in resolve(guide, plan) for tid in step_templates(s)}
    planned |= {tid for s in [*guide.get("before", []), *guide.get("after", [])] for tid in step_templates(s)}
    for a in guide.get("not_collected", []):
        if a["template"] in planned:
            out.append(f"not_collected: {a['template']} is also a step in a plan; Abstract does not keep its records")
    return out


def unreached(guides_by_cloud: dict[str, dict], templates: dict) -> list[str]:
    """Templates no plan uses and no guide lists as advanced: the orphans nobody would find."""
    used: set[str] = set()
    for g in guides_by_cloud.values():
        for plan in g.get("plans", []):
            for s in resolve(g, plan):
                used |= set(step_templates(s))
        used |= {a["template"] for a in g.get("advanced", [])}
        used |= {a["template"] for a in g.get("not_collected", [])}
    # A build input kept out of every guide on purpose (not_for_customers) is not an orphan.
    used |= {tid for tid, t in templates.items() if t.raw.get("not_for_customers")}
    return sorted(set(templates) - used)
