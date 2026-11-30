#!/usr/bin/env python3
"""J3, lab only. Post captured records to OUR QA1 collector, so Abstract (not a lab sender) delivers them to Sentinel.

  python3 j3_send.py <collector-configuration-id> <run-id> <manifest.json> [--dry-run]

The records (simulated from captured samples, the same corpus J2 posted straight to the rules):
- windows: the 63 QA1 Windows captures (corpus/base/qa1/windows_4624|4625|4672|4688): 57 Security-channel XML records
  (49 Event XML, 8 XML inside an OpenTelemetry body) that the windows lane selects, and 6 structured OpenTelemetry
  records that no lane selects (they belong on the main rule);
- tgw: the 3 AWS Transit Gateway flow log records from the VPC flow corpus (no lane selects them; main rule).
Each record is synth.clean()ed and flattened the way the lab feed posts (wb_feed.py), every raw time a lane reads is
moved to the send time with the lab's retime.py (only the time value changes; event.original stays the capture), the
envelope @timestamp is the send time, and transaction_id carries <run>-<token>-<n>: the run marker we search QA1 by,
because Abstract assigns its own event id at ingest. The manifest records, per marker, the expected route and table.

Pins: QA1 only (harness client: tenant IXu3wzoGTW); the collector must be one whose name starts with aliensfault-lane-;
its token is read from the configuration at run time, held in memory and never written or printed.
"""
import argparse, collections, datetime as dt, json, os, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from q import api, TENANT  # noqa: E402
LAB = os.path.join(HERE, '..', 'src', 'tools', 'sentinel-solution', 'lab')
if not os.path.exists(os.path.join(LAB, 'retime.py')):
    LAB = os.path.join(HERE, '..')  # tools/sentinel-solution/lab (retime.py)
sys.path.insert(0, HERE)
from q import H as HARNESS  # noqa: E402  (harness path from the environment; see q.py)
sys.path.insert(0, LAB)
import synth          # noqa: E402
from flatten import flatten  # noqa: E402
import retime         # noqa: E402

BASE = os.path.normpath(os.path.join(HARNESS, '..', 'corpus', 'base'))
HOST = 'https://http-collector-4b0a9f9733.qa1.abstractsecurity.dev/v2/logs?token='


def windows_records():
    out = []
    for n in ('windows_4624', 'windows_4625', 'windows_4672', 'windows_4688'):
        out += [json.loads(l) for l in open(os.path.join(BASE, 'qa1', n + '.jsonl')) if l.strip()]
    return out


def tgw_records():
    rows = [json.loads(l) for l in open(os.path.join(BASE, 'parsed', 'vpcflow.jsonl')) if l.strip()]
    return [e for e in rows if str(e.get('product')) == 'Transit Gateway Flow Logs']


def lane_selects_windows(e):
    """The windows-securityevent lane's selection (native-lanes.generated.json selectKql), evaluated here on the record."""
    o = str((e.get('event') or {}).get('original', ''))
    return (str(e.get('vendor', '')).lower() == 'microsoft' and str(e.get('product', '')).lower() == 'windows'
            and ((o.startswith('<Event') and '<Channel>Security</Channel>' in o) or '\\u003cChannel\\u003eSecurity\\u003c/Channel\\u003e' in o))


def build(run, now_iso):
    when = retime.parse_now(now_iso)
    docs, meta = [], {}
    for tok, recs in (('win', windows_records()), ('tgw', tgw_records())):
        for n, e in enumerate(recs):
            sel = lane_selects_windows(e)
            fired = retime.retime_raw(str((e.get('event') or {}).get('original', '')), when)[1]
            r = retime.retime_event(e, when)
            f = flatten(synth.clean(r))
            f['@timestamp'] = now_iso
            marker = f'{run}-{tok}-{n}'
            f['transaction_id'] = marker
            docs.append(f)
            meta[marker] = {'token': tok, 'shape': ('security-xml' if sel else 'structured') if tok == 'win' else 'transit-gateway',
                            'expected_route': 'aliensfault-lane-windows' if sel else 'main', 'expected_table': 'SecurityEvent' if sel else 'main rule (one table)',
                            'retimed': fired, 'vendor': e.get('vendor'), 'product': e.get('product'),
                            'event_code': (e.get('event') or {}).get('code'), 'has_SystemTime': 'SystemTime' in str((e.get('event') or {}).get('original', '')),
                            'original': f.get('event.original')}
    return docs, meta


def post(url, batch):
    body = json.dumps(batch).encode()
    for attempt in range(5):
        req = urllib.request.Request(url, data=body, method='POST', headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status
        except urllib.error.HTTPError as ex:
            if ex.code < 500 and ex.code != 429:
                return ex.code
        except Exception:
            pass
        time.sleep(2 * (attempt + 1))
    return 599


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('collector'); ap.add_argument('run'); ap.add_argument('manifest')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    assert TENANT == 'IXu3wzoGTW'
    now_iso = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
    docs, meta = build(a.run, now_iso)
    print('records', len(docs), dict(collections.Counter(m['shape'] for m in meta.values())),
          'retimed', dict(collections.Counter(x for m in meta.values() for x in m['retimed'])))
    status = collections.Counter()
    if not a.dry_run:
        c, cfg = api('GET', '/v2/configurations/' + a.collector)
        if c != 200 or not str(cfg.get('name', '')).startswith('aliensfault-lane-'):
            sys.exit(f'collector read {c} name={cfg.get("name") if isinstance(cfg, dict) else None}: refusing to post')
        url = HOST + cfg['parameters']['token']
        for k in range(0, len(docs), 50):
            status[post(url, docs[k:k + 50])] += 1
    json.dump({'run': a.run, 'sent_at': now_iso, 'collector': a.collector, 'http_status_counts': {str(k): v for k, v in status.items()},
               'label': 'simulated from captured samples', 'events': meta}, open(a.manifest, 'w'), indent=1)
    print('sent_at', now_iso, 'http', dict(status))
    if status and set(status) - {200, 202, 204}:
        sys.exit(1)


if __name__ == '__main__':
    main()
