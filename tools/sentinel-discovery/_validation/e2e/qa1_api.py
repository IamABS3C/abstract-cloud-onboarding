"""Minimal QA1 API client for the Sentinel e2e lab. Reads the QA profile key from the macOS keychain (never prints it).
Refuses anything but the QA1 base URL and tenant, so it cannot touch a customer tenant.

    from qa1_api import api
    api('GET', '/v1/configurations/<id>', params={'vendor_account_id': TENANT})
    api('POST', '/v2/configurations/', form={...}, files={'ecs_pipelines': ('default.yml', text)})
"""
import json
import subprocess
import urllib.parse
import urllib.request
import uuid

BASE = 'https://api.qa1.abstractsecurity.dev'
TENANT = 'IXu3wzoGTW'
_key = None


def _k():
    global _key
    if _key is None:
        kc = subprocess.run(['grep', '-m1', '^KC=', '/Users/mherbert/.claude/dist/integrations-lab/bin/profile.sh'], capture_output=True, text=True).stdout.split('=', 1)[1].strip().strip('"\'')
        _key = subprocess.run(['security', 'find-generic-password', '-s', kc, '-a', 'profile:QA:api_key', '-w'], capture_output=True, text=True, check=True).stdout.strip()
    return _key


def api(method, path, params=None, body=None, form=None, files=None):
    url = BASE + path + ('?' + urllib.parse.urlencode(params, doseq=True) if params else '')
    headers = {'Authorization': 'Bearer ' + _k(), 'X-AS-Vendor-Account-ID': TENANT, 'Accept': 'application/json'}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); headers['Content-Type'] = 'application/json'
    elif form is not None or files is not None:
        b = uuid.uuid4().hex
        parts = []
        for k, v in (form or {}).items():
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        for k, (fn, content) in (files or {}).items():
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: application/x-yaml\r\n\r\n'.encode() + content.encode() + b'\r\n')
        data = b''.join(parts) + f'--{b}--\r\n'.encode(); headers['Content-Type'] = f'multipart/form-data; boundary={b}'
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            t = r.read().decode()
            return r.status, (json.loads(t) if t.strip().startswith(('{', '[')) else t)
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        return e.code, (json.loads(t) if t.strip().startswith(('{', '[')) else t)
