"""Add Learn's documented columns for the tables the kit profiles to fixtures/documented-columns.json.
Run: python3 -I fetch_table_columns.py   (needs network to learn.microsoft.com)"""
import html, json, os, re, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, 'fixtures', 'documented-columns.json')
PS1 = os.path.join(os.path.dirname(HERE), 'Get-SentinelInventory.ps1')
block = re.search(r'\$ProfileDims = \[ordered\]@\{(.*?)\n\}', open(PS1, encoding='utf-8').read(), re.S).group(1)
tables = re.findall(r'^\s*(\w+)\s*=', block, re.M)
doc = json.load(open(FX))
for t in tables:
    url = 'https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/' + t.lower()
    page = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60).read().decode()
    i = page.find('id="columns"')
    seg = page[i:i + 400000] if i >= 0 else page
    cols = sorted(set(html.unescape(c).strip() for c in re.findall(r'<tr>\s*<td[^>]*>([^<]+)</td>\s*<td[^>]*>[^<]*</td>', seg)))
    doc['tables'][t] = {'url': url, 'columns': cols}
    print(t, len(cols))
doc['_source'] = doc['_source'].split(';')[0] + '; profile tables added 2026-11-02'
json.dump(doc, open(FX, 'w'), indent=1)
