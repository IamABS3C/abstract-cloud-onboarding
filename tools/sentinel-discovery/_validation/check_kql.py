"""Static checks for the kit (no Azure access). Exits 1 on any failure.

1. Workbook JSON parses and validates against Microsoft's workbook schema (fixtures/workbook.schema.json,
   copied from github.com/microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json).
   Plus kit rules: only item types 1/3/9/11, only queryType 0 (Logs) and 1 (Resource Graph), every grid exportable,
   every tab has content.
2. The KQL in Get-SentinelInventory.ps1 (expanded with Days=30, DeviceDays=1), queries.kql and the workbook are identical.
3. Every Log Analytics query names only documented tables, and every identifier it uses is a documented column of
   that table, a KQL keyword/function, or an alias the query itself defines (fixtures/documented-columns.json, from Learn).
4. Resource Graph queries use only the resources / insightsresources tables and Learn-listed resource types.
Run: python3 -I check_kql.py
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
fails, passes = [], []


def check(cond, msg):
    (passes if cond else fails).append(msg)


# ---------- 1. workbook ----------
wb_path = os.path.join(KIT, 'Sentinel-Inventory-Workbook.json')
wb = json.load(open(wb_path, encoding='utf-8'))
check(True, 'workbook JSON parses')
try:
    import jsonschema
    schema = json.load(open(os.path.join(HERE, 'fixtures', 'workbook.schema.json')))
    errs = sorted(jsonschema.Draft7Validator(schema).iter_errors(wb), key=lambda e: list(e.path))
    for e in errs[:10]:
        fails.append('schema: %s at %s' % (e.message, list(e.path)))
    check(not errs, 'workbook validates against Microsoft workbook.json schema (%d errors)' % len(errs))
except ImportError:
    fails.append('jsonschema not installed: schema validation not run')

tab_keys = set()
for it in wb['items']:
    check(it['type'] in (1, 3, 9, 11), 'item type allowed: %s (%s)' % (it['type'], it.get('name')))
    if it['type'] == 11:
        tab_keys = {l['subTarget'] for l in it['content']['links']}
        check(it['content']['style'] == 'tabs', 'links item is tabs')
    if it['type'] == 3:
        c = it['content']
        check(c['queryType'] in (0, 1), 'queryType is Logs(0) or Resource Graph(1): %s' % it['name'])
        check(c.get('showExportToExcel') is True, 'grid exportable to Excel: %s' % it['name'])
        if c['queryType'] == 0:
            check(c.get('resourceType') == 'microsoft.operationalinsights/workspaces', 'Logs item resourceType: %s' % it['name'])
        else:
            check(c.get('resourceType') == 'microsoft.resourcegraph/resources' and c.get('crossComponentResources') == ['{Subscription}'], 'ARG item scope: %s' % it['name'])
visible = {it['conditionalVisibility']['value'] for it in wb['items'] if it['type'] == 3 and it.get('conditionalVisibility')}
for k in sorted(tab_keys):
    check(k in visible, 'tab "%s" has at least one query grid' % k)

# ---------- 2. same KQL everywhere ----------
norm = lambda s: re.sub(r'\s+', ' ', s).strip()
kql_src = open(os.path.join(KIT, 'queries.kql'), encoding='utf-8').read()
blocks = {}
for m in re.finditer(r'^// @query (\S+) (\S+) engine=(\w+)\n(.*?)^// @end', kql_src, re.S | re.M):
    qid, name, engine, body = m.groups()
    blocks[qid] = (engine, '\n'.join(l for l in body.splitlines() if not l.lstrip().startswith('//')).strip())
ps1 = open(os.path.join(KIT, 'Get-SentinelInventory.ps1'), encoding='utf-8').read()
script_kql = dict(re.findall(r"^\$Kql\.(\w+) = @'\n(.*?)\n'@", ps1, re.S | re.M))
expand = lambda s: s.replace('{DAYS1}', '31').replace('{DAYS}', '30').replace('{DEVDAYS}', '1')
pairs = {'UsageByTable': 'A1', 'UsageLastSeen': 'A2', 'UsageDaily': 'A3', 'ConnectorHealth': 'A4', 'RuleHealth': 'A5',
         'Agents': 'A6', 'CefSenders': 'A7', 'SyslogSenders': 'A8', 'BenefitsUsed': 'A9',
         'SentinelAudit': 'A11', 'DcrLogErrors': 'A12'}
check(set(script_kql) == set(pairs), 'script defines exactly the expected KQL blocks: %s' % sorted(script_kql))
for k, qid in pairs.items():
    check(k in script_kql and norm(expand(script_kql[k])) == norm(blocks[qid][1]), 'script %s == queries.kql %s' % (k, qid))
for it in wb['items']:
    if it['type'] == 3:
        qid = it['name'].split(' ')[0]
        check(norm(it['content']['query']) == norm(blocks[qid][1]), 'workbook %s == queries.kql' % it['name'])

# ---------- 3. Log Analytics identifiers ----------
doc = json.load(open(os.path.join(HERE, 'fixtures', 'documented-columns.json')))['tables']
KQL_WORDS = set('''where ago startofday now and or summarize sumif by min max make_set sum order asc desc sort project extend join kind
leftouter on let countif count arg_max case startswith between true false not isempty take tostring tolower split mv-expand mv
expand project-away render columnchart in has contains parse with todouble dcount round'''.split())
for qid, (engine, kql) in sorted(blocks.items()):
    if engine != 'la':
        continue
    code = re.sub(r'"[^"]*"|\'[^\']*\'', '""', kql)
    tables = [t for t in doc if re.search(r'(?<![\w.])%s(?![\w])' % t, code)]
    first = re.match(r'(?:let \w+ = [^;]+;\s*)?(\w+)', code).group(1)
    check(first in doc, '%s: source table %s is documented' % (qid, first))
    aliases = set(re.findall(r'(?<![=!<>])\b(\w+)\s*=(?!=)', code))
    for pm in re.finditer(r'\bparse\s+\w+\s+with\s+([^|\n]+)', code):  # parse targets are columns the query defines
        aliases |= set(re.findall(r'(?<!")\b([A-Za-z_]\w*)\b(?!")', pm.group(1)))
    cols = set()
    for t in tables:
        cols |= set(doc[t]['columns'])
    idents = set(re.findall(r'(?<![\w.$])([A-Za-z_]\w*)', code))
    unknown = sorted(i for i in idents - KQL_WORDS - aliases - set(tables) - cols if not re.fullmatch(r'\d+\w*', i))
    check(not unknown, '%s: every identifier is a documented column, keyword or local alias%s' % (qid, '' if not unknown else ' -> UNKNOWN ' + ', '.join(unknown)))

# ---------- 4. Resource Graph queries ----------
ARG_TYPES = {'microsoft.insights/datacollectionrules', 'microsoft.insights/datacollectionendpoints', 'microsoft.insights/datacollectionruleassociations',
             'microsoft.operationalinsights/workspaces', 'microsoft.operationsmanagement/solutions',
             'microsoft.sentinelplatformservices/sentinelplatformservices', 'microsoft.insights/workbooks', 'microsoft.logic/workflows',
             'microsoft.insights/privatelinkscopes', 'microsoft.keyvault/vaults', 'microsoft.authorization/policyassignments',
             'microsoft.operationalinsights/clusters', 'microsoft.web/sites'}  # kit 1.3: dedicated clusters, Standard Logic Apps  # last one: named by the Sentinel data lake onboarding page, not the ARG list
arg_queries = [(qid, kql) for qid, (engine, kql) in blocks.items() if engine == 'arg']
arg_queries += [('ps1-' + str(i), q) for i, q in enumerate(re.findall(r"\$q = @'\n(.*?)\n'@", ps1, re.S))]
for qid, kql in arg_queries:
    tabs = set(re.findall(r'^\s*(resources|insightsresources|policyresources)\b', kql, re.M)) | set(re.findall(r'\(\s*(resources|insightsresources|policyresources)\b', kql))
    check(bool(tabs), '%s: Resource Graph table is resources/insightsresources' % qid)
    types = set(t.lower() for t in re.findall(r"type =~ '([^']+)'", kql))
    check(types and types <= ARG_TYPES, '%s: resource types are Learn-listed (%s)' % (qid, ', '.join(sorted(types))))

# ---------- 4b. table profile columns ----------
std = set(json.load(open(os.path.join(HERE, 'fixtures', 'documented-columns.json')))['standardColumns']['columns'])
pblock = re.search(r'\$ProfileDims = \[ordered\]@\{(.*?)\n\}', ps1, re.S).group(1)
pdims = re.findall(r"^\s*(\w+)\s*=\s*@\('(\w+)', '(\w+)'\)", pblock, re.M)
check(len(pdims) == len(re.findall(r'^\s*\w+\s*=', pblock, re.M)), 'every ProfileDims entry has exactly two columns')
for t, a, b in pdims:
    cols = set(doc.get(t, {}).get('columns', [])) | std
    check(t in doc, 'profile table %s has a Learn column list' % t)
    missing = [c for c in (a, b, '_BilledSize', '_IsBillable', 'TimeGenerated') if c not in cols]
    check(not missing, 'profile %s: columns %s, %s and the standard columns are documented%s' % (t, a, b, '' if not missing else ' -> MISSING ' + ', '.join(missing)))

# ---------- 5. script safety (static) ----------
az_lines = [l.strip() for l in ps1.splitlines() if re.search(r'(^|[\s(&])az\s', l) and not l.strip().startswith('#')]
calls = [l for l in az_lines if re.search(r'&\s*az\b', l)]
check(len(calls) == 3 and any('@argArray' in l for l in calls) and any('account show' in l for l in calls) and any('az version' in l for l in calls),
      'only three az invocations in the script: rest wrapper, account show, version (%d found)' % len(calls))
check(not re.search(r"--method',\s*'(put|patch|delete)", ps1, re.I) and 'Invoke-RestMethod' not in ps1 and 'Invoke-WebRequest' not in ps1,
      'no PUT/PATCH/DELETE and no direct HTTP cmdlets in the script')

print('\n'.join('PASS  ' + p for p in passes))
print('\n'.join('FAIL  ' + f for f in fails))
print('passed=%d failed=%d' % (len(passes), len(fails)))
sys.exit(1 if fails else 0)
