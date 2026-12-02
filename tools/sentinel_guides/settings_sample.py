"""The sample output of get-abstract-settings.sh that both guides show, recorded from a real run in the lab and masked in code.

    python -m tools.sentinel_guides.settings_sample --record manual|arm OUTDIR CONSOLE.log [LAB_NAME=GUIDE_NAME ...]

OUTDIR holds the abstract-sentinel-settings.csv the run wrote, CONSOLE.log what it printed. Every GUID becomes
xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx, every rule immutable ID dcr-xxxx…, the endpoint's host name keeps only its shape, and
the lab's resource group, app and workspace names become the names the guides use. The result goes to settings_sample.json,
which the guides read; nothing in it comes from a hand edit."""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

FILE = Path(__file__).resolve().parent / "settings_sample.json"
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
DCR = re.compile(r"dcr-[0-9a-f]{32}")
HOST = re.compile(r"https://([a-z0-9-]+)-[a-z0-9]{4}\.([a-z0-9]+-\d)\.ingest\.monitor\.azure\.com")


def mask(text: str, names: dict[str, str]) -> str:
    text = GUID.sub("xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", text)
    text = DCR.sub("dcr-" + "x" * 32, text)
    text = HOST.sub(r"https://\1-xxxx.\2.ingest.monitor.azure.com", text)
    for lab, guide in sorted(names.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(lab, guide)
    return text


def load() -> dict:
    return json.loads(FILE.read_text()) if FILE.is_file() else {}


def csv_rows(kind: str, limit: int | None = None) -> list[list[str]]:
    rows = list(csv.reader(io.StringIO(load()[kind]["csv"])))
    return rows if limit is None else rows[:limit]


def record(kind: str, outdir: Path, console: Path, names: dict[str, str]) -> dict:
    data = load()
    data[kind] = {"console": mask(console.read_text().strip("\n"), names),
                  "csv": mask((outdir / "abstract-sentinel-settings.csv").read_text(), names),
                  "masked": "GUIDs, rule immutable IDs and the endpoint host masked; lab names replaced by the guide's names"}
    FILE.write_text(json.dumps(data, indent=2) + "\n")
    return data[kind]


if __name__ == "__main__":
    kind, outdir, console, *pairs = sys.argv[2:] if sys.argv[1] == "--record" else sys.exit(__doc__)
    rec = record(kind, Path(outdir), Path(console), dict(p.split("=", 1) for p in pairs))
    print(rec["console"])
