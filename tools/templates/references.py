"""Official Google documentation that the Google Cloud guide, walkthrough and templates link to.

tools/guides/references/google.json is the reviewed list. Every URL in it was fetched and its final URL
and title checked; tools/guides/check-references.py checks them again (it needs the network: the
check-references workflow runs it weekly and on every change to the list, and scripts/release.sh runs it
before anything is published). A page links a topic id from the list, never a URL typed by hand, so every link a customer
clicks is one somebody verified.

The gate here is offline: https only, allowed hosts only, docs.cloud.google.com rather than the old
cloud.google.com (an old URL can answer 200 with a "page not found" body), Terraform pages pinned to
/latest/, unique topic ids, a title and a summary for every entry, and status 200 with an ISO retrieved date.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

PATH = Path(__file__).resolve().parents[1] / "guides" / "references" / "google.json"
ALLOWED_HOSTS = {"docs.cloud.google.com", "developers.google.com", "registry.terraform.io"}
# The documentation hosts a page may link only through the list. cloud.google.com is here so a link to
# it is caught; shell.cloud.google.com (the Open in Cloud Shell button) and console links are not.
POLICED_HOSTS = ALLOWED_HOSTS | {"cloud.google.com"}
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_URL = re.compile(r"https?://[^\s<>()\[\]\"'`|]+")


class ReferenceError(Exception):
    pass


def load(path: Path = PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def index(entries: list[dict] | None = None) -> dict[str, dict]:
    """topic_id -> entry, for the reviewed list unless another is given."""
    return {e["topic_id"]: e for e in (load() if entries is None else entries)}


# A sentence shown beside a link wherever it is listed, when what this repo does differs from the page's advice
# on purpose. Without it a reader "fixes" the difference: here, an alert moved to the regional backlog metric
# Google recommends, which was measured near-silent.
NOTES = {
    "https://docs.cloud.google.com/pubsub/docs/monitoring#monitoring_the_backlog": (
        "We alert on the global oldest_unacked_message_age anyway: measured on a live subscription it reported every minute, while the regional metric wrote 8 points in 24 hours (docs/public/gcp/TROUBLESHOOTING.md, the backlog check)."),
}


def note(url: str) -> str:
    """The sentence to show beside a link, or ""."""
    return NOTES.get(url, "")


def problems(entries: list[dict]) -> list[str]:
    out: list[str] = []
    for tid, n in Counter(e.get("topic_id") for e in entries).items():
        if n > 1:
            out.append(f"topic_id {tid} appears {n} times")
    for e in entries:
        tid = e.get("topic_id") or "(no topic_id)"
        if not _ID.match(str(e.get("topic_id", ""))):
            out.append(f"{tid}: topic_id must be lower case letters, digits, - and _")
        if not str(e.get("title", "")).strip():
            out.append(f"{tid}: no title")
        if not str(e.get("covers", "")).strip():
            out.append(f"{tid}: no covers")
        url = str(e.get("url", ""))
        parts = urlsplit(url)
        if parts.scheme != "https":
            out.append(f"{tid}: {url} is not https")
        if parts.hostname == "cloud.google.com":
            out.append(f"{tid}: {url} uses cloud.google.com; link docs.cloud.google.com instead")
        elif parts.hostname not in ALLOWED_HOSTS:
            out.append(f"{tid}: {url} is not an allowed host ({', '.join(sorted(ALLOWED_HOSTS))})")
        if parts.hostname == "registry.terraform.io" and "/latest/" not in parts.path:
            out.append(f"{tid}: {url} is not pinned to /latest/")
        # Reviewed means fetched: HTTP 200 on the day named. An entry with another status, or no date, was
        # never checked (round 2 m12: a 404 entry with an empty date passed every gate).
        status = e.get("status")
        if type(status) is not int or status != 200:
            out.append(f"{tid}: status {status!r} is not 200; fetch the page (tools/guides/check-references.py)")
        retrieved = str(e.get("retrieved", ""))
        try:
            dated = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", retrieved)) and bool(date.fromisoformat(retrieved))
        except ValueError:
            dated = False
        if not dated:
            out.append(f"{tid}: retrieved {e.get('retrieved')!r} is not an ISO date (YYYY-MM-DD)")
    return out


def id_problems(ids: list[str], idx: dict[str, dict], where: str) -> list[str]:
    """What is wrong with one step's or one template's list of topic ids."""
    out = [f"{where}: unknown documentation id {i}" for i in ids if i not in idx]
    out += [f"{where}: documentation id {i} is listed twice" for i, n in Counter(ids).items() if n > 1]
    titles = Counter(idx[i]["title"] for i in dict.fromkeys(ids) if i in idx)
    # Link text is the page title, and anchors of one page share it: two would read as one link twice.
    out += [f"{where}: {n} documentation ids have the same title {t!r}; keep the one that fits"
            for t, n in titles.items() if n > 1]
    return out


def resolve(ids: list[str], idx: dict[str, dict], where: str) -> list[dict]:
    """[{title, url}] for each id, in order. An unknown id is an error that names it."""
    unknown = [i for i in ids if i not in idx]
    if unknown:
        raise ReferenceError(f"{where}: unknown documentation id {', '.join(unknown)}")
    return [{"title": idx[i]["title"], "url": idx[i]["url"]} for i in ids]


def template_problems(templates, idx: dict[str, dict]) -> list[str]:
    """Every Google Cloud template lists at least one page; every listed id is known. AWS and Azure
    templates may list none yet."""
    out: list[str] = []
    for t in templates:
        ids = t.raw.get("references", [])
        where = f"{t.cloud}/{t.id}"
        if t.cloud == "gcp" and not ids:
            out.append(f"{where}: no references (Google documentation topic ids)")
        out += id_problems(ids, idx, where)
    return out


def is_policed(url: str) -> bool:
    return urlsplit(url).hostname in POLICED_HOSTS


def urls(text: str) -> list[str]:
    """Every http(s) URL in a text, without the punctuation Markdown puts after it."""
    return [m.group(0).rstrip(".,;:") for m in _URL.finditer(text)]
