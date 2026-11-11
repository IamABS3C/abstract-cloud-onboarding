"""Measure event.category per parsed corpus and write categories.json.

  bash scripts/venv-python.sh -m tools.sentinel_playbook.measure_categories [--corpus DIR]

The data-lake route selects events by event.category, so a lake option may only name categories
this file shows the source's corpus actually carries. `null` counts events with no category.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CORPUS = Path("/Users/mherbert/Documents/GitHub/abstract-customer-os/report-output/sentinel-destination-2026-11-07/simulation/corpus/base/parsed")


def measure(corpus_dir: Path) -> dict:
    corpora = {}
    for f in sorted(corpus_dir.glob("*.jsonl")):
        counts: Counter = Counter()
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            cat = (json.loads(line).get("event") or {}).get("category")
            for c in (cat if isinstance(cat, list) and cat else [cat]):
                counts["null" if c in (None, "") else str(c)] += 1
        corpora[f.stem] = dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    return {"corpus_path": str(corpus_dir), "measured": date.today().isoformat(), "field": "event.category", "corpora": corpora}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--out", default=str(HERE / "categories.json"))
    a = ap.parse_args(argv)
    data = measure(Path(a.corpus))
    Path(a.out).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"{len(data['corpora'])} corpora -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
