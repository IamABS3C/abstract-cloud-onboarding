#!/usr/bin/env python3
"""J3 families, lab only. One spec drives the QA1 route filters AND the offline expectation, so the counts we compare
against are computed from the same conditions the routes run.

  j3_families.py blocks                         print the Allow block per family and the main-route Drop block
  j3_families.py send <collector> <run> <manifest> [--dry-run]

FAMILY[f] is a list of groups (OR between groups, AND inside a group); each condition is (field, op, value), ops as the
pipeline FILTER spells them (EQUALS, CONTAINS, DOES_NOT_CONTAIN, NOT_EQUALS, IN_LIST), case-insensitive. The family
route carries Allow(FAMILY[f]); the main route carries Drop(OR of every family, windows included).

The send set (simulated from captured samples; the corpora J0-J2 used, capped so the run stays small) includes records
that must stay on the main rule (findings, Falcon API events, F5 LTM/AFM/APM, Transit Gateway, Cisco routers, Netskope,
Squid, unparsed Linux lines): the negative controls for every family filter. Raw times are retimed with retime.py,
@timestamp is the send time, transaction_id = <run>-<token>-<n>.
"""
import collections, datetime as dt, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LAB = os.path.join(HERE, '..', 'src', 'tools', 'sentinel-solution', 'lab')
if not os.path.exists(os.path.join(LAB, 'retime.py')):
    LAB = os.path.join(HERE, '..')
sys.path.insert(0, LAB)
from q import H as HARNESS  # noqa: E402  (harness path from the environment; see q.py)

NOT_FINDING = ('type', 'NOT_EQUALS', 'finding')
FAMILY = {
    'csl': [[NOT_FINDING, ('event.original', 'CONTAINS', 'CEF:')],
            [('vendor', 'EQUALS', 'Cisco'), ('product', 'EQUALS', 'ASA')],
            [('vendor', 'EQUALS', 'Fortinet'), ('product', 'EQUALS', 'Fortigate')],
            [('vendor', 'EQUALS', 'F5 Networks'), ('product', 'EQUALS', 'BIG-IP'), ('event.module', 'EQUALS', 'ASM')],
            [('vendor', 'EQUALS', 'Zscaler'), ('product', 'EQUALS', 'Cloud NSS Feed')]],
    'syslog': [[NOT_FINDING, ('vendor', 'IN_LIST', ['Linux', 'Nutanix', 'Infoblox']), ('event.original', 'DOES_NOT_CONTAIN', 'CEF:')],
               [NOT_FINDING, ('vendor', 'EQUALS', 'ISC'), ('product', 'EQUALS', 'BIND DNS')],
               [NOT_FINDING, ('vendor', 'EQUALS', 'Sophos'), ('product', 'EQUALS', 'XG Firewall')],
               [NOT_FINDING, ('vendor', 'EQUALS', 'Veeam'), ('product', 'EQUALS', 'Veeam Backup & Replication')]],
    'cloud': [[('vendor', 'EQUALS', 'AWS'), ('product', 'IN_LIST', ['Cloudtrail', 'VPC Flow Logs'])]],
    'endpoint': [[('vendor', 'EQUALS', 'Crowdstrike'), ('product', 'EQUALS', 'Falcon Data Replicator')]],
    'saas': [[('vendor', 'EQUALS', 'okta'), ('event.original', 'CONTAINS', 'eventType')],
             [('vendor', 'EQUALS', 'Cisco'), ('product', 'EQUALS', 'Umbrella')]],
}
WINDOWS = [[('vendor', 'EQUALS', 'Microsoft'), ('event.original', 'CONTAINS', 'SystemTime')]]


def get(e, path):
    cur = e
    for p in path.split('.'):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        elif isinstance(cur, dict) and path in cur:   # flat dotted key
            return cur[path]
        else:
            return None
    return cur


def cond_true(e, c):
    f, op, v = c
    x = get(e, f)
    xs = '' if x is None else str(x).lower()
    if op == 'EQUALS':
        return x is not None and xs == str(v).lower()
    if op == 'NOT_EQUALS':
        return xs != str(v).lower()          # a missing field is "not equal" (inferred platform semantics; measured by controls)
    if op == 'CONTAINS':
        return str(v).lower() in xs
    if op == 'DOES_NOT_CONTAIN':
        return str(v).lower() not in xs
    if op == 'IN_LIST':
        return x is not None and xs in [str(y).lower() for y in v]
    raise ValueError(op)


def match(e, groups):
    return any(all(cond_true(e, c) for c in g) for g in groups)


def family_of(e):
    hits = [f for f, g in FAMILY.items() if match(e, g)] + (['windows'] if match(e, WINDOWS) else [])
    return hits


def fcond(c):
    f, op, v = c
    d = {'field': f, 'value': '' if op == 'IN_LIST' else v, 'fieldType': 'String', 'caseSensitive': False, 'field_operation': op}
    if op == 'IN_LIST':
        d['values'] = v
    return d


NEVER = ('vendor', 'EQUALS', 'aliensfault-never-matches')   # QA1 refuses a FILTER with empty top-level conditions (measured 400)


def block(groups, allow):
    if len(groups) == 1:
        b = {'operator': 'and', 'groups': [], 'conditions': [fcond(c) for c in groups[0]]}
    else:
        b = {'operator': 'or', 'conditions': [fcond(NEVER)],
             'groups': [{'operator': 'and', 'groups': [], 'conditions': [fcond(c) for c in g]} for g in groups]}
    if allow:
        b['config'] = {'field_operation': 'ALLOW'}
    return b


def main_drop_block():
    return block([g for f in FAMILY for g in FAMILY[f]] + WINDOWS, allow=False)


def _orig(e):
    return str((e.get('event') or {}).get('original', ''))


def ibx(p):
    """Infoblox: every CEF capture plus the first 30 records, each capture ONCE. The two selections overlap (the CEF capture
    also sits in the first 30), and sending it twice gave it two markers and counted both deliveries (Devin, PR #78)."""
    allr = p.corpus('infoblox')()
    out, seen = [], set()
    for e in [e for e in allr if 'CEF:' in _orig(e)] + allr[:30]:
        if _orig(e) not in seen:
            seen.add(_orig(e))
            out.append(e)
    return out


def records():
    import prove_lanes as p
    C, Q, O = p.corpus, p.qa1, p.org_repo
    cap = lambda loader, n: (lambda: loader()[:n])  # noqa: E731
    sets = [('panw', C('panw')), ('ckp', C('checkpoint')), ('fgt', C('fortigate')), ('asa', cap(C('cisco-asa'), 30)), ('f5', C('f5')),
            ('zs', C('zscaler')), ('lnx', C('linux')),
            ('ibx', lambda: ibx(p)),
            ('bind', C('bind')), ('sophos', cap(O('sophos_firewall'), 40)), ('veeam', lambda: [e for e in O('veeam_backup')() if str(e.get('vendor', '')).lower() == 'veeam'][:40]),
            ('ct', C('cloudtrail')), ('vpc', C('vpcflow')), ('fdr', Q('crowdstrike_fdr')), ('falcon', C('falcon')),
            ('okta', C('okta')), ('umb', C('umbrella')), ('rtr', cap(C('router'), 30)), ('nsk', C('netskope')), ('squid', C('squid'))]
    for tok, load in sets:
        for n, e in enumerate(load()):
            yield tok, n, e


def send(collector, run, manifest, dry):
    import synth, retime
    from flatten import flatten
    from q import api, TENANT
    from j3_send import post, HOST
    assert TENANT == 'IXu3wzoGTW'
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
    when = retime.parse_now(now)
    docs, meta = [], {}
    for tok, n, e in records():
        fam = family_of(e)
        fired = retime.retime_raw(str((e.get('event') or {}).get('original', '')), when)[1]
        f = flatten(synth.clean(retime.retime_event(e, when)))
        f['@timestamp'] = now
        mk = f'{run}-{tok}-{n}'
        f['transaction_id'] = mk
        docs.append(f)
        meta[mk] = {'token': tok, 'families': fam, 'expected_route': fam[0] if len(fam) == 1 else ('main' if not fam else 'AMBIGUOUS'),
                    'vendor': e.get('vendor'), 'product': e.get('product'), 'type': e.get('type'), 'retimed': fired,
                    'original': f.get('event.original')}
    amb = [k for k, m in meta.items() if m['expected_route'] == 'AMBIGUOUS']
    print('records', len(docs), 'expected by route', dict(collections.Counter(m['expected_route'] for m in meta.values())), 'ambiguous', len(amb))
    if amb:
        sys.exit('a record matches two families: fix the spec first')
    status = collections.Counter()
    if not dry:
        c, cfg = api('GET', '/v2/configurations/' + collector)
        if c != 200 or not str(cfg.get('name', '')).startswith('aliensfault-lane-'):
            sys.exit('refusing: not our collector')
        url = HOST + cfg['parameters']['token']
        for k in range(0, len(docs), 50):
            status[post(url, docs[k:k + 50])] += 1
    json.dump({'run': run, 'sent_at': now, 'collector': collector, 'http_status_counts': {str(k): v for k, v in status.items()},
               'label': 'simulated from captured samples', 'events': meta}, open(manifest, 'w'), indent=1)
    print('sent_at', now, 'http', dict(status))


if __name__ == '__main__':
    if sys.argv[1] == 'blocks':
        print(json.dumps({f: block(g, True) for f, g in FAMILY.items()} | {'main_drop': main_drop_block()}, indent=1))
    else:
        send(sys.argv[2], sys.argv[3], sys.argv[4], '--dry-run' in sys.argv)
