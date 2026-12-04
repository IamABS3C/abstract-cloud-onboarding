"""What lights up in Microsoft Sentinel for each vendor option: generated from data/vendor-content.json.

data/vendor-content.json is the vendor content inventory (built 2026-12-03 from the Azure-Sentinel repository at the commit
it names, the solution's lane definitions and the lab workspace's Content hub catalog): one record per Microsoft analytics
rule, hunting query, workbook, parser and playbook that reads a table a vendor option fills, with a verdict on whether
it reads that table as Abstract fills it. Every verdict is a static read of the query, not a run against data, so the
page words them as "reads the columns Abstract writes" and "also needs", never as "fires".

data/best-practice.json holds Microsoft Learn's best-practice points the inventory collected, with their URLs.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "vendor-content.json"
BEST = HERE / "data" / "best-practice.json"
SEV = {"High": 0, "Medium": 1, "Low": 2, "Informational": 3}
# Solutions from other data-pipeline vendors never appear by name on the page.
# Netskope is kept off the page by its wording gate as well.
OTHER_PIPELINES = re.compile(r"cribl|databahn|bindplane|tenzir|edge ?delta|observo|onum|datadog observability|netskope", re.I)
STANDALONE = "(Content hub standalone item)"


@lru_cache(maxsize=1)
def data() -> dict:
    return json.loads(DATA.read_text())


@lru_cache(maxsize=1)
def best_practice() -> list[dict]:
    return json.loads(BEST.read_text())["points"]


def _records(option: str, kind: str) -> list[dict]:
    return [r for r in data()["records"] if r["vendor_option"] == option and r["kind"] == kind and not r.get("deprecated")
            and not OTHER_PIPELINES.search((r["solution"] or "") + " " + r["name"])]


def _best(recs: list[dict]) -> dict[str, dict]:
    """One record per item (a rule can read several tables): the one with the best verdict."""
    order = {"yes": 0, "conditional": 1, "no": 2}
    out: dict[str, dict] = {}
    for r in recs:
        k = r.get("id") or r["name"]
        if k not in out or order[r["satisfies_our_data"]] < order[out[k]["satisfies_our_data"]]:
            out[k] = r
    return out


def solution_name(name: str) -> str:
    return "Content hub, standalone item" if name == STANDALONE else name


def needs(rec: dict) -> str:
    """What a rule needs besides the table Abstract fills, in customer words (from the inventory's reason)."""
    r = rec.get("reason") or ""
    out = []
    m = re.search(r"fires only if the header is\s+(.+?)(?:;|$)", r)
    if m:
        out.append(f"The source's CEF header names the vendor exactly as the rule filters on it: {m.group(1).strip()}.")
    elif "sub-parsers accept" in r:
        out.append("The source's CEF header names a vendor Microsoft's ASIM parser accepts.")
    m = re.search(r"written for (.+?) data with no", r)
    if m:
        out.append(f"Events from {m.group(1)}: its logic looks for that product's events.")
    m = re.search(r"source line carries (.+?)(?:; also needs|; uses watchlist|$)", r)
    if m:
        words = [w.strip() for w in m.group(1).split(";") if w.strip()]
        out.append("The source's syslog line contains the text the rule looks for: " + ", ".join(f'"{w}"' for w in words) + ".")
    m = re.search(r"uses watchlist\(s\) ([\w, ]+)", r)
    if m:
        out.append(f"The watchlist {m.group(1).strip()} filled in.")
    if "optional" in r and "route" in r:
        out.append("The matching ASIM table switched on (asimSchemas).")
    if "event types" in r and "maps into" in r:
        out.append("Event types that Abstract maps into that table.")
    if "columns read but not written" in r:
        out.append("Some columns it reads stay empty, so it can match less than on Microsoft's own collection.")
    m = re.search(r"also needs table\(s\) ([\w, ]+)", r)
    if m:
        out.append(f"Also needs {m.group(1).strip()} in the workspace.")
    if not out:
        out.append("Nothing more: it reads only columns Abstract writes." if rec["satisfies_our_data"] == "yes" else "See the rule's query.")
    return " ".join(out)


def summary(option: str, install_ids: list[str]) -> dict:
    """Counts and top items for one vendor option. install_ids: the Content hub solutions the template installs for it."""
    rules = _best(_records(option, "analytics_rule"))
    ids = set(install_ids)
    count = lambda rs, v: sum(1 for x in rs if x["satisfies_our_data"] == v)  # noqa: E731
    inst = [r for r in rules.values() if r.get("solution_contentId") in ids]
    # The top rules: high severity first, reading the table directly (not through an ASIM parser). Three that read it as
    # Abstract fills it, then three that need something more, the solutions this template installs first.
    rank = lambda r: (r["read_path"] != "direct", SEV.get(r.get("severity") or "", 9), r.get("solution_contentId") not in ids, r["name"])  # noqa: E731
    cand = [r for r in rules.values() if r["satisfies_our_data"] != "no" and not r["asim"]]
    top = (sorted((r for r in cand if r["satisfies_our_data"] == "yes"), key=rank)[:3]
           + sorted((r for r in cand if r["satisfies_our_data"] == "conditional"),
                    key=lambda r: (r.get("solution_contentId") not in ids, *rank(r)))[:3])
    by_kind = {}
    for kind in ("hunting_query", "workbook", "parser", "playbook"):
        items = _best(_records(option, kind))
        useful = [x for x in items.values() if x["satisfies_our_data"] != "no"]
        by_kind[kind] = {"all": len(items), "useful": len(useful),
                         "installed": sorted({x["name"] for x in useful if x.get("solution_contentId") in ids})}
    return {"rules": len(rules), "yes": count(rules.values(), "yes"), "conditional": count(rules.values(), "conditional"),
            "no": count(rules.values(), "no"),
            "installed": {"rules": len(inst), "yes": count(inst, "yes"), "conditional": count(inst, "conditional"), "no": count(inst, "no")},
            "top": [{"name": r["name"], "severity": r.get("severity") or "", "solution": solution_name(r["solution"]), "verdict": r["satisfies_our_data"],
                     "needs": needs(r), "url": r.get("file_url", "")} for r in top],
            "kinds": by_kind}


def workbooks_for(option: str, install_ids: list[str]) -> list[dict]:
    """The Microsoft workbooks in the solutions the template installs for this option that read its table."""
    ids = set(install_ids)
    items = _best(_records(option, "workbook"))
    return sorted(({"name": w["name"], "solution": w["solution"], "verdict": w["satisfies_our_data"], "url": w.get("file_url", "")}
                   for w in items.values() if w.get("solution_contentId") in ids and w["satisfies_our_data"] != "no"),
                  key=lambda w: (w["verdict"] != "yes", w["solution"], w["name"]))


def gap(option: str, s: dict) -> str:
    """Where Microsoft ships nothing that reads the table as Abstract fills it."""
    if s["rules"] == 0:
        return "Microsoft ships no analytics rule that reads this table."
    if s["yes"] == 0 and s["conditional"] == 0:
        return "No Microsoft analytics rule reads this table as Abstract fills it."
    if s["yes"] == 0:
        return "No Microsoft analytics rule reads this table without something more: each one below names what it needs."
    if s["installed"]["rules"] == 0:
        return "The solutions installed for this vendor carry no analytics rule for this table; the rules counted come from other solutions."
    return ""
