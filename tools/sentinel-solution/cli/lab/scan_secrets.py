#!/usr/bin/env python3
"""Count the ACME API key (read from the keychain inside this process, never printed) and secret-shaped strings in every
evidence file 300-349 and every log, JSON record and HTML report the lab runs wrote. A planted value proves the scan finds
what it looks for. Prints counts only."""
import re, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
EV = HERE.parents[1] / "lab" / "evidence"
key = subprocess.run(["security", "find-generic-password", "-a", "profile:acme:api_key", "-w"], capture_output=True, text=True).stdout.strip()
assert len(key) > 10, "keychain key not readable"
shapes = {"jwt": re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
          "bearer": re.compile(r"(?i)bearer\s+[A-Za-z0-9\-\._~\+/=]{16,}")}
files = sorted(p for p in EV.glob("3[0-4][0-9]-*") if p.is_file()) + sorted(p for p in (HERE / "runs").rglob("*") if p.is_file())
def scan(paths):
    hits = {"acme_key": 0, **{k: 0 for k in shapes}}
    for p in paths:
        t = p.read_text(errors="replace")
        hits["acme_key"] += t.count(key)
        for k, rx in shapes.items():
            hits[k] += len(rx.findall(t))
    return hits
with tempfile.TemporaryDirectory() as d:
    planted = Path(d) / "planted.log"
    planted.write_text(f"x {key} y Bearer abcdefghijklmnopqrstuvwxyz z eyJabcdefghijkl.eyJabcdefghijkl.abcdefghijklmn\n")
    control = scan([planted])
print(f"positive control (one planted of each): {control}")
print(f"files scanned: {len(files)}")
print(f"found: {scan(files)}")
sys.exit(0 if all(control.values()) and not any(scan(files).values()) else 1)
