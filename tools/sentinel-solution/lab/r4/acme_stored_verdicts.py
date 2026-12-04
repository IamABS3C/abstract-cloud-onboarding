import json, subprocess, urllib.request, urllib.error, concurrent.futures as cf
key = subprocess.run(["security","find-generic-password","-a","profile:acme:api_key","-w"],capture_output=True,text=True).stdout.strip()
allx=json.load(open('acme-all-insights.json'))
v=[x for x in allx if x.get('verdict_at')]
def get(n):
    req=urllib.request.Request(f"https://api.abstractsecurity.app/v1/insights/{n}/verdict",headers={"Authorization":"Bearer "+key,"x-as-vendor-account-id":"k5ZkaL1zrx"})
    try:
        with urllib.request.urlopen(req,timeout=60) as r: return n,r.status,json.loads(r.read())
    except urllib.error.HTTPError as e: return n,e.code,e.read().decode()[:300]
with cf.ThreadPoolExecutor(6) as ex: res=list(ex.map(get,[x['nanoid'] for x in v]))
json.dump(res,open('acme-verdicts.json','w'),indent=1)
