"""Every vendor lane, for both guides: the "Every vendor" table and, for the manual guide, one file per lane option.

Nothing here is typed by hand. The lanes, their order and their families come from the files the template itself loads:
templates/azure/azure-destination-sentinel-solution/content/native-lanes.generated.json, native-vendors.json (okta) and
lane-precedence.json. The plain-words name of each option and the Microsoft Content hub solution that reads its table come
from tools/sentinel-solution/form/build_forms.py VENDOR_SOLUTIONS (the labels the Deploy to Azure form shows), read through
tools/sentinel_playbook/families.py, with the syslog vendor list from tools/sentinel-solution/lanes/src/lanes.config.json.

The dataflows in each lane file (rules: every rule the template builds for Check Point plus that option; laneDataFlows: the
option compiled on its own) are computed from the compiled template (azuredeploy.json) by tools/templates/armeval.py,
not copied from the catalog, because the template rewrites a lane's selection when another lane earlier in
lane-precedence.json is on the same rule (each event lands in one table only), and the catch-all drops every lane's events
when store once is on. A lane compiled on its own is the catalog's dataflow; tests/test_sentinel_manual_guide.py checks both.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from tools.sentinel_guides.manual_files import CHECKPOINT_PARAMS, compiled_rules
from tools.sentinel_playbook import families

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"
LANES_CONFIG = REPO / "tools/sentinel-solution/lanes/src/lanes.config.json"
MAIN = "abstract-dcr"
CATCH_ALL = "Custom-AbstractEventLogs_CL"


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    """Every lane (one dataflow each): native-vendors.json and native-lanes.generated.json, in lane-precedence.json order."""
    gen = json.loads((CONTENT / "native-lanes.generated.json").read_text())["lanes"]
    ven = json.loads((CONTENT / "native-vendors.json").read_text())["vendors"]
    order = json.loads((CONTENT / "lane-precedence.json").read_text())["order"]
    by = {l["name"]: dict(l, option=l.get("option", l["name"]), family=l.get("family", "main")) for l in ven + gen}
    assert sorted(by) == sorted(order), "lane-precedence.json and the lane catalogs disagree"
    return [by[n] for n in order]


def family_text() -> dict[str, str]:
    return json.loads((CONTENT / "native-lanes.generated.json").read_text())["families"]


def options() -> list[dict]:
    """One row per nativeVendors option, in precedence order (the first lane of the option decides its place)."""
    solutions = families._forms().VENDOR_SOLUTIONS
    rows: dict[str, dict] = {}
    for l in catalog():
        o = l["option"]
        table = l["outputStream"].split("-", 1)[1]
        if o not in rows:
            meta = solutions[o]
            rows[o] = {"option": o, "label": meta["label"], "family": l["family"], "familyOnly": bool(l.get("familyOnly")),
                       "solution": families.DISPLAY_NAMES.get(o) or meta.get("solution", ""), "optIn": l.get("optIn", ""),
                       "default": l.get("default", True), "lanes": [], "tables": [], "newTables": []}
        r = rows[o]
        r["lanes"].append(l["name"])
        if table not in r["tables"]:
            r["tables"].append(table)
        if "table" in l and l["table"]["name"] not in [t["name"] for t in r["newTables"]]:
            r["newTables"].append(l["table"])
    return list(rows.values())


def syslog_vendors() -> list[str]:
    return json.loads(LANES_CONFIG.read_text())["syslogVendors"]


def params_for(option: str) -> dict:
    """The template parameters for Check Point plus this option (the option alone when it is csl-cef)."""
    row = next(r for r in options() if r["option"] == option)
    vendors = list(dict.fromkeys(CHECKPOINT_PARAMS["nativeVendors"] + [option]))
    p = dict(CHECKPOINT_PARAMS, nativeVendors=vendors)
    if row["familyOnly"]:
        p["laneFamilies"] = [row["family"]]
    return p


def rule_name(option: str) -> str:
    row = next(r for r in options() if r["option"] == option)
    return f"{MAIN}-{row['family']}" if row["familyOnly"] else MAIN


def _strip(flow: dict) -> dict:
    return {"streams": flow["streams"], "destinations": flow["destinations"], "outputStream": flow["outputStream"],
            "transformKql": flow["transformKql"]}


def moved_with_family(option: str) -> list[str]:
    """Other Check Point options that run on this option's family rule once its family is in laneFamilies (csl-cef with
    zscaler-nss-web): the template moves every lane of a listed family to the family rule."""
    row = next(r for r in options() if r["option"] == option)
    if not row["familyOnly"]:
        return []
    return [o for o in CHECKPOINT_PARAMS["nativeVendors"] if o != option
            and next(r for r in options() if r["option"] == o)["family"] == row["family"]]


def lane_file(option: str) -> dict:
    """What to change in the manual guide's rules for this option, computed from the template."""
    row = next(r for r in options() if r["option"] == option)
    target = rule_name(option)
    rules = compiled_rules(params_for(option))
    alone = compiled_rules(dict(CHECKPOINT_PARAMS, nativeVendors=[option],
                                **({"laneFamilies": [row["family"]]} if row["familyOnly"] else {})))
    own = [f for f in alone[target]["dataFlows"] if f["outputStream"] != CATCH_ALL or target != MAIN]
    base = [_strip(f) for f in compiled_rules(CHECKPOINT_PARAMS)[MAIN]["dataFlows"]]
    moved = moved_with_family(option)
    how = ("For each entry in rules: copy abstract-dcr-checkpoint.template.json, replace its dataFlows array with that "
           "entry's dataFlows, and deploy it with dataCollectionRuleName set to that entry's name. An entry with changed "
           "false is the Check Point rule as it is. A rule other than abstract-dcr is new: give it the error logging and "
           "the role of steps 7 and 8, and its own Abstract destination.")
    return {
        "option": option,
        "takes": row["label"],
        "family": row["family"],
        "familyOnly": row["familyOnly"],
        "rule": target,
        "alsoMoves": moved,
        "how": how,
        "tables": [{"name": t["name"], "plan": "Analytics", "columns": t["columns"]} for t in row["newTables"]],
        "rules": [{"name": n, "changed": [_strip(f) for f in r["dataFlows"]] != base if n == MAIN else True,
                   "dataFlows": [_strip(f) for f in r["dataFlows"]]} for n, r in rules.items()],
        "laneDataFlows": [_strip(f) for f in own],
        "selectKql": [l["selectKql"] for l in catalog() if l["option"] == option],
        "generatedFrom": "templates/azure/azure-destination-sentinel-solution/azuredeploy.json through tools/templates/armeval.py",
    }


def table_command(t: dict) -> str:
    cols = " ".join(f"{c['name']}={c['type']}" for c in t["columns"])
    return (f'az monitor log-analytics workspace table create -g "$RG" --workspace-name "$WS" -n {t["name"]} \\\n'
            f"  --plan Analytics --columns {cols} -o none")


def build_files(out: Path) -> list[str]:
    """Writes files/lanes/<option>.dataflow.json for every option; returns their names relative to files/."""
    d = Path(out) / "lanes"
    d.mkdir(parents=True, exist_ok=True)
    names = []
    for r in options():
        n = f"{r['option']}.dataflow.json"
        (d / n).write_text(json.dumps(lane_file(r["option"]), indent=2) + "\n")
        names.append(f"lanes/{n}")
    return names


# ---------------------------------------------------------------------------------------------------------------------
# The "Every vendor" table, the same rows in both guides
# ---------------------------------------------------------------------------------------------------------------------
def _takes(r: dict) -> str:
    """The option's label from the form, with the syslog vendor list spelled out where the label names a vendor list."""
    return r["label"]


def _family_cell(r: dict) -> str:
    if r["family"] == "main":
        return "main (always on the main rule)"
    if r["familyOnly"]:
        return f"{r['family']}: only on its family rule <code>abstract-dcr-{r['family']}</code>"
    return f"{r['family']}: on the main rule, or on <code>abstract-dcr-{r['family']}</code> when {r['family']} is in laneFamilies"


def rows(manual: bool) -> list[tuple[str, ...]]:
    from html import escape as e
    out = []
    for r in options():
        tables = ", ".join(f"<code>{e(t)}</code>" for t in r["tables"])
        sol = e(r["solution"]) if r["solution"] else "None: Microsoft's built-in ASIM parsers read this table"
        notes = []
        if r["optIn"]:
            notes.append("Opt-in: " + e(r["optIn"]))
        if r["default"] is False and not r["optIn"]:
            notes.append("Pick it only if you use its table.")
        moved = moved_with_family(r["option"])
        if moved:
            notes.append(f"With {e(r['family'])} in laneFamilies, Check Point's <code>{'</code>, <code>'.join(moved)}</code> lane moves to "
                         f"<code>abstract-dcr-{e(r['family'])}</code> too, so Check Point is then sent to that rule's destination.")
        takes = e(_takes(r)) + ("".join(f"<div class='when'>{n}</div>" for n in notes))
        cells = [f"<code>{e(r['option'])}</code>", takes, tables, _family_cell(r), sol]
        if manual:
            cells.append(f"<a href='files/lanes/{e(r['option'])}.dataflow.json' download>{e(r['option'])}.dataflow.json</a>")
        out.append(tuple(cells))
    return out


def head(manual: bool) -> tuple[str, ...]:
    h = ("nativeVendors option", "Takes", "Sentinel table", "Lane family", "Microsoft Content hub solution")
    return h + ("File",) if manual else h


def families_html() -> str:
    from html import escape as e
    items = "".join(f"<li><b>{e(f)}</b>: {e(t)}</li>" for f, t in family_text().items() if f != "main")
    return f"<ul class='plain'>{items}</ul>"


def order_text() -> str:
    return ", ".join(dict.fromkeys(l["option"] for l in catalog()))
