#!/usr/bin/env python3
"""Lab only: run a lane's transform as a log query over rows already in AbstractEventLogs_CL (no DCR change, no wait).
usage: query_lane.py <lane> [--min 120] [--tail '<extra kql>']  Env WS. csl-cef cannot run here: parse_cef_dictionary exists only in DCR transforms."""
import json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent.parent
lane, *a = sys.argv[1:]
mins = a[a.index('--min')+1] if '--min' in a else '120'
tail = a[a.index('--tail')+1] if '--tail' in a else ' | take 5'
cat = {l['name']: l for l in json.load(open(HERE/'native-lanes.generated.json'))['lanes']}
kql = cat[lane]['transformKql']
prelude = f"let source = AbstractEventLogs_CL | where TimeGenerated > ago({mins}m) | extend ['type']=acs_type, ['id']=acs_id;\n"
import os
q = prelude + kql + tail
r = subprocess.run(['az','monitor','log-analytics','query','-w',os.environ['WS'],'--analytics-query',q,'-o','json'],capture_output=True,text=True)
print(r.stdout if r.returncode==0 else r.stderr[:1500])
