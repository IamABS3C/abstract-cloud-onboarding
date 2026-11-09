"""Rebuild asim_builtin_sources.json: which tables each Microsoft-shipped ASIM source parser reads.

    1. Download every Parsers/ASim*/Parsers/vim*.yaml from Azure/Azure-Sentinel (pin the commit) into a folder.
    2. cd into that folder and run: python3 -I <path>/asim_extract.py   -> writes ../asim_map_raw.json
    3. Keep only names that are Azure Monitor tables (Learn reference toc.json) or end in _CL, map vim*Native parsers
       to their ASim*Logs table, and record the commit and date (see the _about text in asim_builtin_sources.json).
Heuristic: identifiers in a table position (statement start, after ( { } ; = , or in a union list) that are followed by
a pipe. String literals and // comments are removed in one pass first.
"""
import yaml, glob, re, json, collections, sys
KW = set('let union where project extend summarize join datatable materialize print range externaldata find search parse lookup invoke'.split())
res = {}
allc = collections.Counter()
for f in sorted(glob.glob('*.yaml')):
    d = yaml.safe_load(open(f))
    q = d['ParserQuery'] or ''
    code = re.sub(r'@?"(?:[^"\\\n]|\\.)*"|@?\'(?:[^\'\\\n]|\\.)*\'|//[^\n]*', lambda m: '' if m.group().startswith('//') else '""', q)
    lets = set(re.findall(r'\blet\s+(\w+)\s*=', code))
    cands = set()
    # identifier followed (possibly after newline) by a pipe, in a table position
    for m in re.finditer(r'(?m)(?:^|(?<=[({};=,]))[ \t\r\n]*([A-Za-z_]\w*)\s*(?=\|)', code):
        cands.add(m.group(1))
    # union lists: union [isfuzzy=true] A, B, C
    for m in re.finditer(r'\bunion\b((?:\s+\w+\s*=\s*\w+)*)\s+([\w\s,()\[\]]+?)(?:\||$|\n\s*\n)', code):
        for t in re.findall(r'[A-Za-z_]\w*', m.group(2)):
            cands.add(t)
    tables = sorted(c for c in cands if c not in lets and c.lower() not in KW and not re.match(r'^(_Im_|_ASim_|vim|ASim|im[A-Z]|_)', c) and not c.islower())
    res[d['ParserName']] = {'schema': d['Normalization']['Schema'], 'product': (d.get('Product') or {}).get('Name'), 'builtin': d['EquivalentBuiltInParser'], 'tables': tables}
    allc.update(tables)
json.dump(res, open('../asim_map_raw.json', 'w'), indent=1)
for t, n in allc.most_common(): print(n, t)
