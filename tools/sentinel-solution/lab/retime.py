#!/usr/bin/env python3
"""Lab only. Move the raw time fields a lane reads to the send time, so a captured record from 2021 is not filtered out.

Every lane that feeds TimeGenerated (or its two-day filter) from a time inside the vendor's raw record (event.original)
would drop a replayed capture: Azure restamps anything older than two days, so the lanes keep only the last two days.
The envelope times (@timestamp, timestamp, ingested_time) are reset by the senders; this module resets the raw ones.

Only the time value changes: the rest of event.original stays byte-identical, so a retimed capture is still the capture.
Each rule is (name, the raw field it rewrites, the lanes that read it, a detector over the raw text, a rewriter).
tools/sentinel-solution/lanes/tests/test_lanes.py fails if a lane's transform reads a raw time that no rule covers.

  retime_event(event, now)   a copy of the ACS event with event.original retimed; now is a UTC datetime
  RAW_TIME_FIELDS            lane -> the raw fields it reads a time from (what the coverage test checks against); a
                             line record's field is its position, #<n> from 0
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

def _fdr(raw):
    if not _json_shape(raw, "event_simpleName", "timestamp"):
        return False
    return bool(re.search(r'"timestamp"\s*:\s*"\d{13}"', raw))


def _fdr_rewrite(raw, now):
    """CrowdStrike FDR: timestamp is epoch milliseconds; ContextTimeStamp and the other *Time fields are epoch seconds.
    Every one moves by the same amount, so their order and gaps stay as captured."""
    old_ms = int(re.search(r'"timestamp"\s*:\s*"(\d{13})"', raw).group(1))
    delta = int(now.timestamp() * 1000) - old_ms
    raw = re.sub(r'("timestamp"\s*:\s*")\d{13}(")', lambda m: m.group(1) + str(old_ms + delta) + m.group(2), raw, count=1)

    def shift(m):
        value = float(m.group(2))
        if value < 1e9:                               # not an epoch time (a zero or a duration)
            return m.group(0)
        new = value + delta / 1000
        text = f"{new:.3f}" if "." in m.group(2) else str(int(new))
        return m.group(1) + text + m.group(3)
    return re.sub(r'("(?:ContextTimeStamp|LogonTime|LogoffTime|ProcessStartTime|ProcessEndTime)"\s*:\s*")(\d+(?:\.\d+)?)(")', shift, raw)


def _windows(raw):
    return "SystemTime=" in raw and ("<Event" in raw or "\\u003cEvent" in raw or "windows-event-log" in raw)


def _windows_rewrite(raw, now):
    stamp = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond:06d}0Z"
    return re.sub(r"(SystemTime=(['\"]))[^'\"]*(\2)", lambda m: m.group(1) + stamp + m.group(3), raw, count=1)


_VPC = re.compile(r"^2 \S+ eni-\S+(?: \S+){11}$")


def _vpc_rewrite(raw, now):
    """AWS VPC Flow, default version 2 line: start (field 11) and end (field 12) are epoch seconds; the flow keeps its length."""
    f = raw.split(" ")
    if f[10].isdigit() and f[11].isdigit():
        length = int(f[11]) - int(f[10])
        f[10] = str(int(now.timestamp()) - length)
        f[11] = str(int(now.timestamp()))
    return " ".join(f)


_UMBRELLA = re.compile(r'^"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"')

RULES += [
    ("fdr-timestamp", "timestamp", ["crowdstrike-fdr-" + s for s in ("audit", "file", "network", "process", "auth", "dns", "registry", "user")],
     _fdr, _fdr_rewrite),
    ("windows-SystemTime", "SystemTime", ["windows-securityevent"], _windows, _windows_rewrite),
    ("vpcflow-start-end", "#10", ["aws-vpcflow"], lambda raw: bool(_VPC.match(raw)), _vpc_rewrite),
    ("umbrella-timestamp", "#0", ["cisco-umbrella-web", "cisco-umbrella-dns", "cisco-umbrella-firewall"],
     lambda raw: bool(_UMBRELLA.match(raw)), lambda raw, now: _UMBRELLA.sub('"' + now.strftime("%Y-%m-%d %H:%M:%S") + '"', raw, count=1)),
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
