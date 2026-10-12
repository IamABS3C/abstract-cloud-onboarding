#!/usr/bin/env python3
"""Re-fetch every page in tools/guides/references/google.json and check it is still the page we reviewed.

  bash scripts/venv-python.sh tools/guides/check-references.py            # every entry
  bash scripts/venv-python.sh tools/guides/check-references.py pubsub-pull # only these topic ids

It needs the network. The check-references workflow runs it weekly and whenever the list or this script
changes, and scripts/release.sh runs it before anything is published; run it yourself when you add an entry.
For each entry it checks:

- the answer is HTTP 200 after redirects;
- the final URL is the catalogue URL (the #anchor is never sent to the server, so it is compared
  without it): a redirect means the page moved, and the catalogue should carry the new URL;
- the page <title> contains the catalogue title, which catches the old cloud.google.com pages that
  answer 200 with a "page not found" body;
- an #anchor still exists on the page (an id= or name= attribute).

registry.terraform.io renders its pages in the browser, so its <title> is always "Terraform Registry"
and its anchors are not in the HTML: for that host only the status and the final URL are checked.

A dropped connection, a timeout, HTTP 429 or a 5xx is tried again, up to three times in all, so one
network hiccup does not stop a release; a 404, a move or a wrong title fails at once. A connection that
drops while the page body is being read (a truncated reply, an SSL EOF) counts as a hiccup too, and an
entry that fails in a way nobody foresaw is a FAIL line for that entry, never a crash of the whole run.

Exit status 1 when any entry fails. Update `retrieved` by hand once you have looked at a page again.
"""
from __future__ import annotations

import html
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

CATALOGUE = Path(__file__).resolve().parent / "references" / "google.json"
CLIENT_RENDERED = {"registry.terraform.io"}
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def _norm(text: str) -> str:
    return " ".join(html.unescape(text).replace("\xa0", " ").split())


TRANSIENT_HTTP = {429, 500, 502, 503, 504}
ATTEMPTS = 3


def _fetch(page: str, timeout: float):
    """(status, final URL, body), or (None, error text, "") once every attempt has failed."""
    req = urllib.request.Request(page, headers={"User-Agent": "Mozilla/5.0 (abstract check-references)"})
    error = ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.geturl(), r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT_HTTP:
                return None, f"HTTP {e.code}", ""
            error = f"HTTP {e.code}"
        # The body is read inside the try, so a drop mid-body is retried like a drop before it:
        # http.client.IncompleteRead is an HTTPException, and ssl.SSLError is an OSError, not a ConnectionError.
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, OSError) as e:
            error = f"could not fetch: {getattr(e, 'reason', None) or e!r}"
        if attempt < ATTEMPTS:
            time.sleep(2 * attempt)
    return None, error, ""


def check(entry: dict, timeout: float = 30) -> list[str]:
    url = entry["url"]
    page, anchor = urldefrag(url)
    status, final, body = _fetch(page, timeout)
    if status is None:
        return [final]
    out = []
    if status != 200:
        out.append(f"HTTP {status}")
    if urldefrag(final)[0].rstrip("/") != page.rstrip("/"):
        out.append(f"moved to {final}")
    if urlsplit(page).hostname in CLIENT_RENDERED:
        return out
    m = TITLE.search(body)
    title = _norm(m.group(1)) if m else ""
    if _norm(entry["title"]) not in title:
        out.append(f"title is {title!r}, not {entry['title']!r}")
    if anchor and not re.search(rf"""\b(?:id|name)=["']{re.escape(anchor)}["']""", body):
        out.append(f"anchor #{anchor} is not on the page")
    return out


def main(argv: list[str]) -> int:
    entries = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    if argv:
        wanted = set(argv)
        entries = [e for e in entries if e["topic_id"] in wanted]
        missing = wanted - {e["topic_id"] for e in entries}
        if missing:
            print(f"unknown topic id(s): {', '.join(sorted(missing))}")
            return 1
    failed = 0
    for e in entries:
        try:
            problems = check(e)
        except Exception as exc:  # noqa: BLE001 - one entry must never stop the others or crash the gate
            problems = [f"the check itself failed: {exc!r}"]
        failed += bool(problems)
        print(f"{'FAIL' if problems else 'ok  '} {e['topic_id']}: {e['url']}" + "".join(f"\n     {p}" for p in problems))
    print(f"{len(entries)} checked, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
