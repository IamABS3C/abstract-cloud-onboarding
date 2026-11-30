#!/usr/bin/env python3
"""J3, QA1 read-only inventory. Pinned to QA1 (IXu3wzoGTW) through the harness client; GETs and read-only searches only.

Writes <out>/qa1-inventory.json and prints a summary:
- every pipeline (SOURCE / ROUTE / DESTINATION) with its configuration, creator and passthrough flag;
- every configuration seen, by GET /v2/configurations/{id}, with integration, active flag and creator
  (secrets and presigned icon URLs are dropped before anything is written);
- the Azure Sentinel destinations, their DCR / stream, and every ROUTE pipeline that feeds each (by destination id);
- SOURCE pipeline volume over the last 24 h (POST /v3/pipelines/metrics/, read-only, summary bytes/eps);
- vendor/product per dataset over the last 24 h (raw-search aggregation, with an impossible-value control);
- the count of active configurations (QA1 has run at a 50-active cap).
"""
import collections, datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q import api, TENANT  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'evidence')
SECRET_KEYS = {'client_secret', 'token', 'password', 'secret', 'api_key', 'apikey', 'private_key', 'access_key', 'secret_key'}


def scrub(o):
    if isinstance(o, dict):
        return {k: ('<redacted>' if (k.lower() in SECRET_KEYS or 'secret' in k.lower() or 'password' in k.lower())
                    else None if k.startswith('icon') else scrub(v)) for k, v in o.items() if not k.startswith('icon')}
    if isinstance(o, list):
        return [scrub(x) for x in o]
    return o


def who(u):
    return (u or {}).get('email') if isinstance(u, dict) else u


def main():
    assert TENANT == 'IXu3wzoGTW'
    c, me = api('GET', '/v2/auth/')
    if c != 200:
        sys.exit(f'GET /v2/auth/ -> {c}: {str(me)[:200]}')
    inv = {'read_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'tenant': TENANT,
           'caller': who(me) if isinstance(me, dict) else None}
    pipes = []
    for pg in range(1, 60):
        c, o = api('GET', '/v2/pipelines/', query={'page_number': pg, 'page_size': 100})
        items = (o or {}).get('items') or [] if c == 200 else []
        if c != 200:
            inv.setdefault('errors', []).append(f'pipelines page {pg}: {c}')
        if not items:
            break
        pipes += items
        if len(pipes) >= (o.get('total_count') or 0):
            break
    inv['pipeline_count'] = len(pipes)
    cfg_ids = set()
    for p in pipes:
        if p.get('configuration_id'):
            cfg_ids.add(p['configuration_id'])
        r = p.get('route') or {}
        for side in ('source_configuration', 'destination_configuration'):
            if (r.get(side) or {}).get('nanoid'):
                cfg_ids.add(r[side]['nanoid'])
    cfgs = {}
    for cid in sorted(cfg_ids):
        c, o = api('GET', f'/v2/configurations/{cid}')
        if c == 200 and isinstance(o, dict):
            cfgs[cid] = {'name': o.get('name'), 'integration': o.get('integration_id') or (o.get('integration') or {}).get('nanoid'),
                         'type': (o.get('integration') or {}).get('type'), 'active': o.get('active'),
                         'created_by': who(o.get('created_by_user') or o.get('created_by')), 'created_at': o.get('created_at'),
                         'parameters': scrub(o.get('parameters')) if 'sentinel' in str(o.get('integration_id') or '').lower() else None}
        else:
            cfgs[cid] = {'error': c}
    inv['configurations'] = cfgs
    inv['active_configurations'] = sum(1 for v in cfgs.values() if v.get('active') is True)
    src = [p for p in pipes if p.get('category') == 'SOURCE']
    routes = [p for p in pipes if p.get('category') == 'ROUTE']
    # volume per SOURCE pipeline, last 24 h (read-only POST)
    vol = {}
    for k in range(0, len(src), 50):
        ids = [p['nanoid'] for p in src[k:k + 50]]
        c, o = api('POST', '/v3/pipelines/metrics/', {'pipeline_ids': ids, 'category': 'SOURCE'})
        if c == 200 and isinstance(o, dict):
            vol.update(o)
    inv['sources'] = sorted([{'pipeline': p['nanoid'], 'configuration': p.get('configuration_id'),
                              'name': (cfgs.get(p.get('configuration_id')) or {}).get('name') or p.get('name'),
                              'integration': (cfgs.get(p.get('configuration_id')) or {}).get('integration'),
                              'active': (cfgs.get(p.get('configuration_id')) or {}).get('active'),
                              'created_by': (cfgs.get(p.get('configuration_id')) or {}).get('created_by') or who(p.get('created_by_user')),
                              'passthrough': p.get('is_passthrough'), 'metrics_24h': (vol.get(p['nanoid']) or {}).get('summary', vol.get(p['nanoid']))}
                             for p in src], key=lambda s: -(((s['metrics_24h'] or {}).get('total_bytes_in') or 0) if isinstance(s['metrics_24h'], dict) else 0))
    sentinel = {cid: v for cid, v in cfgs.items() if 'sentinel' in str(v.get('integration') or '').lower()}
    inv['sentinel_destinations'] = {}
    for cid, v in sentinel.items():
        feeding = [{'route_pipeline': r['nanoid'], 'route_name': r.get('name'), 'passthrough': r.get('is_passthrough'),
                    'source': ((r.get('route') or {}).get('source_configuration') or {}).get('nanoid'),
                    'source_name': (cfgs.get(((r.get('route') or {}).get('source_configuration') or {}).get('nanoid')) or {}).get('name'),
                    'route_id': (r.get('route') or {}).get('nanoid'), 'created_by': who(r.get('created_by_user'))}
                   for r in routes if ((r.get('route') or {}).get('destination_configuration') or {}).get('nanoid') == cid]
        inv['sentinel_destinations'][cid] = dict(v, routes=feeding)
    # vendor/product per dataset, last 24 h, with an impossible-value control
    end = dt.datetime.now(dt.timezone.utc)
    win = {'start_time': (end - dt.timedelta(hours=24)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'end_time': end.strftime('%Y-%m-%dT%H:%M:%SZ')}
    c, o = api('POST', '/v2/streamviewer/raw-search', dict(win, size=0, track_total_hits=True, query={'query_string': {'query': 'vendor:"zzz_nope_qqq"'}}))
    inv['vendor_control'] = {'status': c, 'total': (o or {}).get('total') if isinstance(o, dict) else str(o)[:200]}
    c, o = api('POST', '/v2/streamviewer/raw-search', dict(win, size=0, track_total_hits=True, query={'match_all': {}},
               aggs={'ds': {'terms': {'field': 'data_stream.dataset', 'size': 200},
                            'aggs': {'v': {'terms': {'field': 'vendor', 'size': 20},
                                           'aggs': {'p': {'terms': {'field': 'product', 'size': 20}}}}}}}), timeout=300)
    inv['vendor_by_dataset_raw'] = {'status': c, 'body': o if c == 200 else str(o)[:500]}
    json.dump(inv, open(os.path.join(OUT, 'qa1-inventory.json'), 'w'), indent=1, default=str)
    print('caller', inv['caller'], 'pipelines', len(pipes), 'configs', len(cfgs), 'active', inv['active_configurations'])
    for cid, v in inv['sentinel_destinations'].items():
        print('SENTINEL', cid, v.get('name'), 'active', v.get('active'), 'by', v.get('created_by'),
              'dcr', (v.get('parameters') or {}).get('data_collection_rule_id'), 'routes', [(r['route_id'], r['source_name']) for r in v['routes']])
    for s in inv['sources'][:60]:
        m = s['metrics_24h'] if isinstance(s['metrics_24h'], dict) else {}
        print('SOURCE', s['configuration'], (s['name'] or '')[:40], s['integration'], 'active', s['active'], 'by', s['created_by'],
              'bytes_in_24h', m.get('total_bytes_in'))


if __name__ == '__main__':
    main()
