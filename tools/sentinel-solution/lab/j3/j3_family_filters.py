#!/usr/bin/env python3
"""J3 families: put the Allow filter (j3_families.FAMILY) on each family route pipeline, and widen the main route's Drop
(qOmppMs9Ws, our own route) to every family, windows included, keeping its SET_FIELD lane-key probe.
Only route pipelines whose source is our aliensfault-lane- collector are touched. Ledger: evidence/qa1-ledger.jsonl.

  j3_family_filters.py allow <route-pipeline> <family>
  j3_family_filters.py main
"""
import random, string, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q import api  # noqa: E402
from j3_create import log  # noqa: E402
import j3_families as F  # noqa: E402

OURS = 'b1JOvVUkM4PGpI536vWzM'
KEYS = ('nanoid', 'name', 'description', 'tags', 'field_operation_type', 'category', 'execution_context', 'is_shared', 'priority', 'block')


def nid():
    return ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(10))


def read(rp):
    c, pl = api('GET', f'/v2/pipelines/{rp}')
    if c != 200 or ((pl.get('route') or {}).get('source_configuration') or {}).get('nanoid') != OURS:
        sys.exit(f'{rp}: not a route from our collector ({c})')
    return pl


def put(rp, pl, fns, kind, **kw):
    c, o = api('PUT', f'/v2/pipelines/{rp}', {'name': pl['name'], 'description': pl.get('description') or '', 'is_passthrough': False, 'functions': fns})
    c2, b = api('GET', f'/v2/pipelines/{rp}')
    log(kind, status=c, route_pipeline=rp, body=o if c >= 300 else None, **kw,
        readback={'is_passthrough': b.get('is_passthrough'), 'functions': [{k: f.get(k) for k in ('nanoid', 'name', 'priority', 'block')} for f in b.get('functions') or []]})
    return c


def allow(rp, fam):
    pl = read(rp)
    if pl.get('functions'):
        sys.exit(f'{rp} already has functions')
    fn = {'nanoid': nid(), 'name': f'aliensfault-lane-{fam}-allow', 'tags': [], 'field_operation_type': 'FILTER', 'category': 'CUSTOM',
          'execution_context': 'PIPELINES', 'is_shared': False, 'priority': 0, 'block': F.block(F.FAMILY[fam], allow=True),
          'description': f'J3 lab: keep only the {fam} family records (j3_families.FAMILY["{fam}"]); everything else is dropped.'}
    put(rp, pl, [fn], 'family-allow', family=fam)


def main():
    rp = 'qOmppMs9Ws'
    pl = read(rp)
    fns = [{k: f.get(k) for k in KEYS} for f in pl['functions']]
    drop = [f for f in fns if f['name'] == 'aliensfault-lane-main-drop-security-xml']
    if len(drop) != 1:
        sys.exit('main drop function not found')
    drop[0]['block'] = F.main_drop_block()
    drop[0]['description'] = 'J3 lab: drop every lane-family record (windows, csl, syslog, cloud, endpoint, saas; j3_families.FAMILY); they go to their family rules.'
    c = put(rp, pl, fns, 'main-drop-widened')
    if c >= 300:   # the platform may refuse a changed block under the same nanoid; then attach it as a new function
        drop[0]['nanoid'] = nid()
        drop[0]['name'] = 'aliensfault-lane-main-drop-families'
        put(rp, pl, fns, 'main-drop-widened-new-function')


if __name__ == '__main__':
    allow(sys.argv[2], sys.argv[3]) if sys.argv[1] == 'allow' else main()
