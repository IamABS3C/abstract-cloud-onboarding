"""Check every external link in a built edition: python3 linkcheck.py dist-public/index.html

A link passes on a 2xx or 3xx answer. Pages behind a sign-in (Falcon documentation, Defender portal, Azure portal)
answer with a redirect to a login page, so those are reported as 'sign-in' rather than failures, and the page must
label them as such. Exit 1 when any link is broken."""
import concurrent.futures as cf
import re
import sys
import urllib.error
import urllib.request

SIGN_IN = re.compile(r"login|signin|sign-in|oauth2|auth0|okta|/sso", re.I)
HDR = {"User-Agent": "Mozilla/5.0 (Macintosh) playbook-linkcheck", "Accept": "text/html,*/*"}


def probe(url):
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers=HDR)
            with urllib.request.urlopen(req, timeout=25) as r:
                final = r.geturl()
                return url, r.status, "sign-in" if SIGN_IN.search(final) and not SIGN_IN.search(url) else "ok", final
        except urllib.error.HTTPError as ex:
            if method == "HEAD" and ex.code in (403, 404, 405, 429, 501):
                continue  # many sites refuse HEAD; try a real GET before judging
            loc = ex.headers.get("Location", "") if ex.headers else ""
            return url, ex.code, "sign-in" if ex.code in (401, 403) or SIGN_IN.search(loc) else "broken", loc
        except Exception as ex:  # noqa: BLE001 - every failure is reported, never swallowed
            if method == "HEAD":
                continue
            return url, 0, "broken", str(ex)[:80]
    return url, 0, "broken", ""


def main(path):
    html = open(path, encoding="utf-8").read()
    urls = sorted({u for u in re.findall(r'href="(https?://[^"#]+)', html)
                   if not re.match(r"https://fonts\.(googleapis|gstatic)\.com/?$", u)})  # preconnect hints, not links
    with cf.ThreadPoolExecutor(12) as ex:
        res = list(ex.map(probe, urls))
    bad = [r for r in res if r[2] == "broken"]
    gated = [r for r in res if r[2] == "sign-in"]
    for u, code, kind, final in sorted(res, key=lambda r: r[2]):
        if kind != "ok":
            print(f"{kind:8} {code} {u} -> {final}")
    print(f"{len(urls)} links: {len(urls) - len(bad) - len(gated)} ok, {len(gated)} sign-in, {len(bad)} broken")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main(sys.argv[1])
