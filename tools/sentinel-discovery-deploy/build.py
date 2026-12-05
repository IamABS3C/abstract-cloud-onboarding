"""Builds the payload this template embeds, from the committed kit in tools/sentinel-discovery, then compiles azuredeploy.json.

    python3 build.py            write payload/* and azuredeploy.json
    python3 build.py --check    exit 1 if payload/* or azuredeploy.json is stale (no writes)

Why a payload: an inline deployment script is capped at 32,000 characters (Microsoft.Resources/deploymentScripts
scriptContent) and the kit script alone is 116 KB. So each container gets a short bootstrap as scriptContent and its files
as one gzip tar, base64-encoded, in an environment variable (the documented cap is 64 KB of environment variables):

  payload/kit.tgz.b64     Get-SentinelInventory.ps1 (unchanged) and scripts/az-shim.ps1     -> run-inventory.ps1 (PowerShell)
  payload/report.tgz.b64  assess.py (unchanged), report/build_html_report.py, the two data files assess.py reads
                          (trimmed to the fields it uses), the Abstract logo                   -> build-report.sh (Azure CLI)
  payload/workbook.json   Sentinel-Inventory-Workbook.json without its $schema line            -> the workbook resource

The bootstrap checks each bundle's SHA-256 (payload/manifest.json, passed in by the template) before extracting it.
Nothing is fetched at deploy time: no external URL, no repository reference.
"""
import argparse
import base64
import gzip
import hashlib
import io
import json
import re
import pathlib
import subprocess
import sys
import tarfile

TOOLS = pathlib.Path(__file__).resolve().parent                   # build.py, report/, tests/ (not published)
REPO = TOOLS.parents[1]
HERE = REPO / 'templates' / 'azure' / 'azure-destination-sentinel-discovery'   # the template folder
KIT = REPO / 'tools' / 'sentinel-discovery'
PAYLOAD = HERE / 'payload'
ENV_CAP = 64 * 1024
SCRIPT_CAP = 32000
ENV_OVERHEAD = 2048   # the non-bundle variables in the template (names, ids, the SAS URL)


def trimmed_asim():
    a = json.loads((KIT / 'report' / 'asim_builtin_sources.json').read_text(encoding='utf-8'))
    return {'commit': a['commit'], 'retrieved': a['retrieved'], 'nativeTables': a['nativeTables'], 'tableToSchemas': a['tableToSchemas'],
            'parsers': {k: {'schema': p.get('schema'), 'builtin': p.get('builtin'), 'tables': p.get('tables', [])} for k, p in a['parsers'].items()}}


def trimmed_features():
    f = json.loads((KIT / 'report' / 'table_features.json').read_text(encoding='utf-8'))
    keep = {t: {k: True for k in ('logsIngestionApi', 'auxiliary') if v.get(k)} for t, v in f['tables'].items() if v.get('logsIngestionApi') or v.get('auxiliary')}
    return {'source': f.get('source'), 'retrieved': f.get('retrieved'), 'tables': keep}


def tgz(files):
    """Deterministic gzip tar of {name: bytes}."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.USTAR_FORMAT) as t:
        for name in sorted(files):
            data = files[name]
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), 0, 0o644, 0, 0, '', ''
            t.addfile(ti, io.BytesIO(data))
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode='wb', compresslevel=9, mtime=0) as g:
        g.write(raw.getvalue())
    return out.getvalue()


# The one GitHub URL a deployable file may carry: the official mark published in a template folder of the public mirror
# (brand.json hosting), loaded by workbook headers where a data URI shows broken. Every other GitHub mention still fails.
sys.path.insert(0, str(REPO))
from tools.templates import homes  # noqa: E402  the public homes (tools/templates/homes.json)
HOSTED_LOGO = re.compile(homes.hosted_logo_pattern().encode())


def _brand(doc):
    import sys
    sys.path.insert(0, str(TOOLS.parent / "sentinel-solution/brand"))
    import apply_brand
    return apply_brand.brand_document(doc, template="azure-destination-sentinel-discovery")


def build_payload():
    j = lambda o: (json.dumps(o, indent=1, sort_keys=True) + '\n').encode()
    kit_files = {'Get-SentinelInventory.ps1': (KIT / 'Get-SentinelInventory.ps1').read_bytes(), 'az': (HERE / 'payload' / 'az-shim.ps1').read_bytes()}
    report_files = {'assess.py': (KIT / 'report' / 'assess.py').read_bytes(), 'build_html_report.py': (TOOLS / 'report' / 'build_html_report.py').read_bytes(),
                    'asim_builtin_sources.json': j(trimmed_asim()), 'table_features.json': j(trimmed_features()),
                    'abstract-logo-black.svg': (KIT / 'customer' / 'abstract-logo-black.svg').read_bytes()}
    wb = json.loads((KIT / 'Sentinel-Inventory-Workbook.json').read_text(encoding='utf-8'))
    wb.pop('$schema', None)
    out = {}
    manifest = {'sources': {}, 'bundles': {}}
    for name, files in (('kit', kit_files), ('report', report_files)):
        blob = tgz(files)
        b64 = base64.b64encode(blob).decode()
        out[f'{name}.tgz.b64'] = b64.encode()
        manifest['bundles'][name] = {'sha256': hashlib.sha256(blob).hexdigest(), 'b64Chars': len(b64), 'files': sorted(files)}
        for f, data in files.items():
            manifest['sources'][f'{name}/{f}'] = hashlib.sha256(data).hexdigest()
    out['workbook.json'] = (json.dumps(_brand(wb), indent=1) + '\n').encode()
    out['manifest.json'] = j(manifest)
    return out, manifest


def problems_of(out, manifest):
    p = []
    total = sum(b['b64Chars'] for b in manifest['bundles'].values())
    for name, b in manifest['bundles'].items():
        if b['b64Chars'] + ENV_OVERHEAD > ENV_CAP:  # one bundle per container, plus that container's other variables
            p.append(f'{name} container needs {b["b64Chars"] + ENV_OVERHEAD} bytes of environment variables; the cap is {ENV_CAP}')
    for f in ('payload/run-inventory.ps1', 'scripts/build-report.sh'):
        n = len((HERE / f).read_text(encoding='utf-8'))
        if n > SCRIPT_CAP:
            p.append(f'{f} is {n} characters; scriptContent is capped at {SCRIPT_CAP}')
    for name, data in out.items():
        if name.endswith('.json') and b'github' in HOSTED_LOGO.sub(b'', data).lower():
            p.append(f'payload/{name} mentions github')
    return p, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--no-compile', action='store_true')
    a = ap.parse_args()
    out, manifest = build_payload()
    problems, _ = problems_of(out, manifest)
    if a.check:
        stale = [n for n, d in out.items() if not (PAYLOAD / n).is_file() or (PAYLOAD / n).read_bytes() != d]
        if stale:
            problems.append('stale payload (run python3 build.py): ' + ', '.join(stale))
        if not a.no_compile:
            r = subprocess.run(['az', 'bicep', 'build', '-f', str(HERE / 'main.bicep'), '--stdout'], capture_output=True, text=True)
            if r.returncode or json.loads(r.stdout) != json.loads((HERE / 'azuredeploy.json').read_text(encoding='utf-8')):
                problems.append('azuredeploy.json is stale or main.bicep does not compile: ' + r.stderr.strip()[-400:])
    else:
        PAYLOAD.mkdir(exist_ok=True)
        for n, d in out.items():
            (PAYLOAD / n).write_bytes(d)
        if not a.no_compile:
            subprocess.run(['az', 'bicep', 'build', '-f', str(HERE / 'main.bicep'), '--outfile', str(HERE / 'azuredeploy.json')], check=True)
    if not a.no_compile and (HERE / 'azuredeploy.json').is_file() and b'github' in HOSTED_LOGO.sub(b'', (HERE / 'azuredeploy.json').read_bytes()).lower():
        problems.append('azuredeploy.json mentions github')
    for n, b in manifest['bundles'].items():
        print(f'{n}: {len(b["files"])} files, {b["b64Chars"]} base64 chars, sha256 {b["sha256"][:16]}')
    if problems:
        print('\n'.join('PROBLEM: ' + x for x in problems), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
