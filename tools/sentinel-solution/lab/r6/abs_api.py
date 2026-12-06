"""One Abstract API request per call, for the round 6 lab. The key is read from the macOS keychain inside this process and
never printed. TENANT=acme|qa1.
  python3 abs_api.py GET /v1/... [--out FILE]      prints the status and a short body; --out saves the JSON body
"""
import json, os, subprocess, sys, urllib.error, urllib.request

T = {"acme": ("https://api.abstractsecurity.app", "k5ZkaL1zrx", "profile:acme:api_key"),
     "qa1": ("https://api.qa1.abstractsecurity.dev", "IXu3wzoGTW", "profile:QA:api_key")}


def req(method, path, body=None, tenant=None, ctype="application/json"):
    base, va, acct = T[tenant or os.environ.get("TENANT", "acme")]
    k = subprocess.run(["security", "find-generic-password", "-s", "abstract-integrations-lab", "-a", acct, "-w"], capture_output=True, text=True).stdout.strip()
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    h = {"Authorization": "Bearer " + k, "X-AS-Vendor-Account-ID": va}
    if data is not None:
        h["Content-Type"] = ctype
    r = urllib.request.Request(base + path, method=method, data=data, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=120) as x:
            return x.status, x.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


if __name__ == "__main__":
    s, b = req(sys.argv[1], sys.argv[2])
    print(sys.argv[1], sys.argv[2], "->", s)
    if "--out" in sys.argv:
        open(sys.argv[sys.argv.index("--out") + 1], "w").write(b.decode(errors="replace"))
    else:
        print((b or b"")[:800].decode(errors="replace"))
