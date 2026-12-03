"""Command blocks and queries of the walkthrough as the page prints them, and the proof each one needs.

A block is printed only when it has run: either the guide it was copied from recorded a lab run (provenance
"Run in the lab"), or `proof.json` beside this file holds a passing run of the exact printed text (keyed by its
SHA-256). PowerShell blocks with no lab run are left off the page. `python -m tools.sentinel_walkthrough.lab` runs
the Azure CLI blocks and the queries in scratch resource groups and writes proof.json.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROOF = HERE / "proof.json"
LAB = "Run in the lab"
PARAMS_OLD, PARAMS_NEW = "checkpoint.parameters.json", "abstract.parameters.json"


def printed(code: str) -> str:
    """The text the page shows: the parameters file is the one the page builds, not the Check Point sample."""
    return code.replace(PARAMS_OLD, PARAMS_NEW)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_proof() -> dict:
    return json.loads(PROOF.read_text()) if PROOF.is_file() else {"blocks": {}, "queries": {}}


def code_blocks(model: dict) -> list[dict]:
    """Every command block in the model: id, step, method, kind, shell, the printed code, its key, provenance."""
    out = []
    for s in model["steps"]:
        for meth, v in s["do"].items():
            if v.get("code"):
                text = printed(v["code"])
                out.append({"id": f"steps.{s['id']}.do.{meth}", "step": s["id"], "method": meth, "kind": v["kind"],
                            "code": text, "key": sha(text), "provenance": v.get("provenance"),
                            "changed": text != v["code"]})
        prep = (s.get("template_does") or {}).get("prepare")
        if prep:
            out.append({"id": f"steps.{s['id']}.template_does.prepare", "step": s["id"], "method": "template", "kind": prep["kind"],
                        "code": prep["code"], "key": sha(prep["code"]), "provenance": prep.get("provenance"), "changed": False})
    return out


def queries(model: dict) -> list[dict]:
    out = []
    for s in model["steps"]:
        for q in s.get("queries", []):
            out.append({"id": f"steps.{s['id']}.queries.{'+'.join(q['tables'])}", "kql": q["kql"], "key": sha(q["kql"]),
                        "tables": q["tables"], "expect": q["expect"], "lab_record": q.get("verified") is not False})
    return out


def block_ok(block: dict, proof: dict | None = None) -> bool:
    proof = load_proof() if proof is None else proof
    if proof["blocks"].get(block["key"], {}).get("status") == "passed":
        return True
    return block["provenance"] == LAB and not block["changed"]


def query_ok(q: dict, proof: dict | None = None) -> bool:
    proof = load_proof() if proof is None else proof
    return q["lab_record"] or proof["queries"].get(q["key"], {}).get("status") == "passed"


def summary(model: dict) -> dict:
    proof = load_proof()
    blocks = code_blocks(model)
    uniq = {}
    for b in blocks:
        uniq.setdefault((b["kind"], b["key"]), b)
    shown = [b for b in uniq.values() if block_ok(b, proof)]
    removed = [b for b in blocks if not block_ok(b, proof)]
    qs = queries(model)
    return {"blocks": len(uniq), "shown": len(shown), "removed": sorted({b["id"] for b in removed}),
            "queries": len(qs), "queries_shown": sum(query_ok(q, proof) for q in qs)}
