#!/usr/bin/env python3
"""Lab only. Move the raw time fields a lane reads to the send time, so a captured record from 2021 is not filtered out.

Every lane that feeds TimeGenerated (or its two-day filter) from a time inside the vendor's raw record (event.original)
would drop a replayed capture: Azure restamps anything older than two days, so the lanes keep only the last two days.
The envelope times (@timestamp, timestamp, ingested_time) are reset by the senders; this module resets the raw ones.

Only the time value changes: the rest of event.original stays byte-identical, so a retimed capture is still the capture.
Each rule is (name, the raw field it rewrites, the lanes that read it, a detector over the raw text, a rewriter).
tools/sentinel-solution/lanes/tests/test_lanes.py fails if a lane's transform reads a raw time that no rule covers.

  retime_event(event, now)   a copy of the ACS event with event.original retimed; now is a UTC datetime
  RAW_TIME_FIELDS            lane -> the raw fields it reads a time from (what the coverage test checks against)
"""
import datetime as dt
import json
import re

ISO_Z = "%Y-%m-%dT%H:%M:%SZ"


def _iso_seconds(now):
    return now.strftime(ISO_Z)


def _iso_millis(now):
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _json_key(key):
    """A detector and a rewriter for one top-level JSON string key, keeping the record's own spacing."""
    pattern = re.compile(r'("' + re.escape(key) + r'"\s*:\s*")[^"]*(")')
    return pattern


def _json_shape(raw, *keys):
    raw = raw.lstrip()
    if not raw.startswith("{"):
        return False
    try:
        record = json.loads(raw)
    except ValueError:
        return False
    return isinstance(record, dict) and all(k in record for k in keys)


_CLOUDTRAIL_TIME = _json_key("eventTime")
_OKTA_TIME = _json_key("published")

# (name, raw field, lanes that read it, detector, rewriter)
RULES = [
    ("cloudtrail-eventTime", "eventTime", ["aws-cloudtrail"],
     lambda raw: _json_shape(raw, "eventVersion", "eventSource", "awsRegion", "eventTime"),
     lambda raw, now: _CLOUDTRAIL_TIME.sub(lambda m: m.group(1) + _iso_seconds(now) + m.group(2), raw, count=1)),
    ("okta-published", "published", ["okta"],
     lambda raw: _json_shape(raw, "uuid", "eventType", "published"),
     lambda raw, now: _OKTA_TIME.sub(lambda m: m.group(1) + _iso_millis(now) + m.group(2), raw, count=1)),
]

RAW_TIME_FIELDS = {}
for _name, _field, _lanes, _detect, _rewrite in RULES:
    for _lane in _lanes:
        RAW_TIME_FIELDS.setdefault(_lane, set()).add(_field)


def retime_raw(raw, now):
    """raw with every matching rule's time moved to now, and the names of the rules that fired."""
    fired = []
    for name, _field, _lanes, detect, rewrite in RULES:
        if detect(raw):
            new = rewrite(raw, now)
            if new != raw:
                fired.append(name)
            raw = new
    return raw, fired


def retime_event(event, now):
    e = json.loads(json.dumps(event))
    ev = e.get("event")
    if isinstance(ev, dict) and isinstance(ev.get("original"), str):
        ev["original"], _ = retime_raw(ev["original"], now)
    return e


def parse_now(text):
    """The senders' sent_at string (2026-11-27T10:00:00.123Z) as an aware datetime."""
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=dt.timezone.utc)
