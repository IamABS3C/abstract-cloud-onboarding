#!/usr/bin/env python3
"""Round 4: count old product names and lab identifiers in OCR text of every screenshot (one line per image: path<TAB>text,
as tools/sentinel-solution/lab/r4/ocr.swift prints it). Exit 1 on any hit.

  find docs/public tools -name '*.webp' -path '*shots*' | xargs swift tools/sentinel-solution/lab/r4/ocr.swift > ocr.tsv
  python3 tools/sentinel-solution/lab/r4/shots_old_names.py ocr.tsv
"""
import re
import sys

OLD = re.compile(r"\(\s*Security Data Pipeline\s*\)|\bAbstract\s*-\s+[A-Z]", re.I)
LAB = re.compile(r"aliensfault|aliensguilt|iammrherb|herbert|\bMatt\b|507fb9e4|35939e4f|bf987b07|a10c8499|abs-r\d|abs-kit|onb-test|"
                 r"z2jneaoqp2alu|rdkarswaom|solution-lab", re.I)
# The portal cuts a long id short ("6140dcbd-ffa2-484d-b28e-912c..."), so two groups are enough to count. Ids in very small type
# are not read at all: look at each picture as well.
GUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]*", re.I)
OK = {"00000000-0000-0000-0000-000000000000", "98785600-1bb7-4fb9-b9fa-19afe2c8a360"}
rows = [l.rstrip("\n").split("\t", 1) for l in open(sys.argv[1]) if "\t" in l]
unreadable = [f for f, t in rows if t == "<unreadable>"]
old = [(f, m.group(0)) for f, t in rows for m in OLD.finditer(t)]
lab = [(f, m.group(0)) for f, t in rows for m in LAB.finditer(t)]
guid = [(f, g) for f, t in rows for g in GUID.findall(t) if not any(o.startswith(g.lower().rstrip("-")) for o in OK)]
print(f"{len(rows)} images read, {len(unreadable)} unreadable; old names {len(old)}, lab identifiers {len(lab)}, unmasked GUIDs {len(guid)}")
for x in unreadable + old + lab + guid:
    print("  ", x)
sys.exit(1 if (unreadable or old or lab or guid) else 0)
