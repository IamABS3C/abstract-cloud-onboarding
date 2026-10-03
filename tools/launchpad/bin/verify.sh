#!/usr/bin/env bash
# verify.sh — the full gate. Run before shipping, after any edit.
#   bash bin/verify.sh
# Exits non-zero on the first real failure. Skips checks whose tool is absent
# (and says so) rather than reporting a false pass.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
FAIL=0
ok(){   printf '  \033[32m✓\033[0m %s\n' "$*"; }
bad(){  printf '  \033[31m✗\033[0m %s\n' "$*"; FAIL=1; }
SKIPPED=0
SKIPS=""
skip(){ printf '  \033[33m–\033[0m %s\n' "$*"; SKIPPED=$((SKIPPED+1)); SKIPS="${SKIPS}\n      – $*"; }
hdr(){  printf '\n\033[1m%s\033[0m\n' "$*"; }

hdr "1 · Python"
python3 -m py_compile launchpad.py make_portable.py bin/ingest_runbook.py \
  && ok "compiles: launchpad.py, make_portable.py, bin/ingest_runbook.py" \
  || bad "python compile failed"

hdr "2 · SPA JavaScript"
if command -v node >/dev/null; then
  python3 - <<'PY' > /tmp/_lp.js
import pathlib
h = pathlib.Path("static/index.html").read_text(encoding="utf-8")
print(h.split("<script>",1)[1].rsplit("</script>",1)[0].replace("__LAUNCHPAD_TOKEN__","T"))
PY
  node --check /tmp/_lp.js && ok "JS parses" || bad "JS syntax error"
  rm -f /tmp/_lp.js
else
  skip "node not installed — JS not parse-checked"
fi
python3 - <<'PY'
import re, pathlib, sys
h = pathlib.Path("static/index.html").read_text(encoding="utf-8")
js = h.split("<script>",1)[1].rsplit("</script>",1)[0]
defined  = set(re.findall(r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", js, re.M))
defined |= set(re.findall(r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=", js, re.M))
BUILT = {"window","document","location","console","JSON","Object","Math","Date","Array","String",
 "Number","Promise","Set","Map","fetch","crypto","performance","sessionStorage","navigator",
 "setTimeout","setInterval","clearInterval","URL","Blob","TextEncoder","Uint8Array","alert","event"}
handlers = re.findall(r'on(?:click|change|input|dragover|dragleave|drop)\s*=\s*["\']([^"\']+)["\']', h)
called=set()
for x in handlers:
    called |= set(re.findall(r"([A-Za-z_$][\w$]*)\s*\(", x))
    called |= set(re.findall(r"\b([A-Z][A-Za-z_$]*)\.", x))
called -= {"writeText","stringify","stopPropagation","preventDefault"}  # member calls on builtins
missing = sorted(n for n in called if n not in defined and n not in BUILT)
# An on*= attribute is TWO contexts: the HTML parser decodes character references
# BEFORE the JS compiles, so esc() (which emits &#39;) lets a quote break out of a JS
# string. Any ${...} landing inside a quoted JS string literal in a handler is a
# defect unless it went through jsArg(). The previous filter here only looked for
# JSON.stringify/writeText and therefore MISSED the real one — do not narrow it again.
risky = []
for m in re.finditer(r'on(?:click|change|input|dragover|drop)="([^"]*)"', h):
    a = m.group(1)
    # a ${...} sitting between single quotes = interpolated into a JS string literal
    for q in re.finditer(r"'[^']*\$\{[^}]*\}[^']*'", a):
        if "jsArg(" not in q.group(0):
            risky.append(q.group(0)[:90])
print(f"  {'✓' if not risky else '✗'} handler JS-string interpolations without jsArg(): {len(risky)}")
for r in risky[:8]: print("      →", r)
if risky: missing = (missing or []) + ["<handler JS-string injection>"]
ids_used = set(re.findall(r'\$\(\s*["\']#([\w-]+)["\']', js))
ids_made = set(re.findall(r'id\s*=\s*["\']([\w-]+)["\']', h))
dyn = set(re.findall(r'id="([\w-]+)\$\{', h))
orphan = sorted(i for i in ids_used - ids_made if not any(i.startswith(d) for d in dyn))
print(f"  {'✓' if not missing else '✗'} {len(handlers)} handlers, undefined refs: {missing or 'none'}")
print(f"  {'✓' if not orphan else '✗'} selectors without a matching id: {orphan or 'none'}")
sys.exit(1 if (missing or orphan) else 0)
PY
[ $? -eq 0 ] || bad "handler/selector wiring"

hdr "2b · Light page: RENDERED handlers compile"
# node --check on the <script> block never sees an on*= attribute. The browser compiles
# each one as its own script, after the HTML parser has decoded character references —
# so a "\n" written into an attribute becomes a real newline inside a JS string, which
# is a syntax error reported as (index):1:NN. That is how the step-2 Download button
# shipped broken while every other check here passed.
if command -v node >/dev/null; then
  python3 bin/check_rendered_handlers.py || bad "rendered handlers do not compile"
else
  skip "node not installed — rendered handlers NOT compiled"
fi

hdr "3 · Generators + guards"
python3 - <<'PY'
import sys; sys.path.insert(0,".")
import launchpad as L
try: import yaml
except ImportError: yaml=None
if yaml:
    class Ldr(yaml.SafeLoader): pass
    for t in ['!Sub','!Ref','!GetAtt','!If','!Not','!Equals','!Join']: Ldr.add_constructor(t, lambda l,n: None)
S=[("s3-new",{"dlq":True}),("s3-existing",{"kms":True}),("cloudwatch-logs",{}),("cloudwatch-metrics",{}),
   ("kinesis",{"kms":True}),("sqs",{"kms":True})]
M=[("direct",[{"name":"a","prefix":"a/"},{"name":"b","prefix":"b/"}]),
   ("sns",[{"name":"a","prefix":"a/"},{"name":"b","prefix":"b/"}]),
   ("eventbridge",[{"name":"a","prefix":"a/","suffix":".gz"},{"name":"b","prefix":"b/"}])]
bad=0
for s,o in S:
    n,y=L.gen_cfn(s,o)
    if yaml:
        try: yaml.load(y,Loader=Ldr)
        except Exception as e: bad+=1; print("  ✗",s,e)
for mode,src in M:
    n,y=L.gen_cfn("multisource",{"routing_mode":mode,"sources":src,"dlq":True,"bucket":"acme-logs"})
    if yaml:
        try: yaml.load(y,Loader=Ldr)
        except Exception as e: bad+=1; print("  ✗",mode,e)
print(f"  {'✓' if not bad else '✗'} 9 CFN templates {'parse clean' if yaml else '(pyyaml absent — generated only)'}")
# guards must raise a HUMAN message, not a stack trace
guards=[("blank",[{"name":"","prefix":""}]),("noname",[{"name":"","prefix":"x/"}]),
        ("badname",[{"name":"Bad!","prefix":"x/"}]),("overlap",[{"name":"a","prefix":"l/"},{"name":"b","prefix":"l/x/"}])]
g=0
for lbl,src in guards:
    try:
        L.gen_cfn("multisource",{"sources":src,"bucket":"acme-logs"}); print("  ✗ guard did not fire:",lbl); bad+=1
    except ValueError as e:
        if len(str(e))>40 and not str(e).startswith(("source overlap","[")): g+=1
        else: print("  ✗ guard message not human:",lbl,e); bad+=1
print(f"  {'✓' if g==4 else '✗'} {g}/4 input guards give human messages")
for scen in ["s3-new","s3-existing","multisource","cloudwatch-logs","kinesis","sqs"]:
    o={"sources":[{"name":"a","prefix":"a/"}],"bucket":"acme-logs","region":"us-east-1","dlq":True}
    for fn in (L.gen_tf,L.gen_cli,L.gen_ansible,L.gen_gha):
        if fn is L.gen_ansible and scen=="multisource":
            # Single-source contract: the playbook REFUSES multisource (one queue per
            # source) instead of silently collapsing N sources into one queue.
            try: fn(scen,o); raise SystemExit("  ✗ ansible/multisource generated instead of refusing")
            except ValueError: pass
            continue
        assert fn(scen,o)[1].strip()
print("  ✓ tf/cli/ansible/gha generate for every scenario (ansible refuses multisource by design)")
# No hardcoded partition anywhere in generated IaC (GovCloud/China fail silently otherwise)
leaks=[]
for scen in ["s3-new","s3-existing","cloudwatch-logs","cloudwatch-metrics","kinesis","sqs"]:
    o={"bucket":"acme-logs","region":"us-east-1","dlq":True,"stream":"s","log_group":"/lg"}
    for nm,body in (L.gen_cfn(scen,o), L.gen_tf(scen,o)):
        # Resources only — a parameter Default echoes the customer's own ARN, and its
        # partition is whatever their account is. This rule is about ARNs we BUILD.
        seg = body[body.index("\nResources:"):] if "\nResources:" in body else body
        if "arn:aws:" in seg: leaks.append(f"{scen}/{nm}")
print(f"  {'✓' if not leaks else '✗'} partition-aware ARNs: {leaks or 'no hardcoded arn:aws:'}")
if leaks: bad+=1
sys.exit(1 if bad else 0)
PY
[ $? -eq 0 ] || bad "generators"

hdr "3a · Generated CloudFormation passes cfn-lint"
# YAML parsing only proves the file is well formed. cfn-lint knows the resource schemas,
# so it catches what parsing cannot: unused Conditions, bad Ref targets, properties that
# do not exist on a type. It found a real one the day it was added — a
# BucketOwnerAccountId parameter emitted in eventbridge mode where nothing consumes it,
# which reads as though cross-account were handled when it is not.
CFNLINT=$(command -v cfn-lint || true)
if [ -z "$CFNLINT" ] && [ -x "$HOME/.local/bin/cfn-lint" ]; then CFNLINT="$HOME/.local/bin/cfn-lint"; fi
if [ -n "$CFNLINT" ]; then
  CD=$(mktemp -d)
  N=$(python3 bin/gen_cfn_samples.py "$CD")
  if OUT=$("$CFNLINT" "$CD"/*.yaml 2>&1); then
    ok "$N templates pass cfn-lint ($("$CFNLINT" --version))"
  else
    bad "cfn-lint findings:"
    printf '%s\n' "$OUT" | head -20
  fi
  rm -rf "$CD"
else
  skip "cfn-lint not installed — templates parsed but NOT schema-checked (pipx install cfn-lint)"
fi

hdr "3b · Generated Terraform actually parses"
TF=$(command -v tofu || command -v terraform || true)
if [ -n "$TF" ]; then
  TD=$(mktemp -d)
  python3 - "$TD" <<'PY'
import sys; sys.path.insert(0,".")
import launchpad as L, os
td=sys.argv[1]
# EVERY scenario gen_tf can emit, including multisource — an unquoted/unaligned map
# key there was invisible while this list stopped at the single-source families.
cases=[("s3-existing",{"bucket":"acme-logs","region":"us-east-1","sqs_queue_arn":"arn:aws:sqs:us-east-1:1:q"}),
       ("s3-new",{"bucket":"nb","region":"us-east-1"}),
       ("cloudwatch-logs",{"log_group":"/aws/lambda/x","region":"us-east-1"}),
       ("cloudwatch-metrics",{"region":"us-east-1"}),
       ("kinesis",{"stream":"s","region":"us-east-1"}),
       ("sqs",{"sqs_queue_arn":"arn:aws:sqs:us-east-1:1:q","region":"us-east-1"}),
       ("crossaccount",{"bucket":"acme-logs","region":"us-east-1","bucket_owner_account":"3"}),
       ("multisource",{"region":"us-east-1","bucket":"acme-logs","sources":[
           {"name":"vpc-flow","prefix":"vpc/","suffix":".gz"},
           {"name":"cloudtrail","prefix":"AWSLogs/","suffix":".json.gz"},
           {"name":"s3-access-logs-for-the-main-bucket","prefix":"access/"}]})]
for i,(scen,o) in enumerate(cases):
    d=os.path.join(td,f"case{i}_{scen}"); os.makedirs(d)
    n,t=L.gen_tf(scen,o); open(os.path.join(d,n),"w",encoding="utf-8").write(t)
PY
  # The multisource HCL instantiates the local ./templates_tf module that ships with the
  # app, so the case dir needs it to validate — the real customer layout, not a stub.
  for d in "$TD"/case*multisource*; do
    [ -d "$d" ] && cp -R templates_tf "$d/templates_tf" 2>/dev/null || true
  done
  TFOK=1
  for d in "$TD"/case*; do
    # fmt -check, NOT fmt. The GitHub Actions workflow this app generates runs
    # `terraform fmt -check`, so unformatted output is a failed customer CI run on
    # our own file — not a style opinion. (Treating it as one hid a real parse error.)
    out=$("$TF" fmt -check -list "$d" 2>&1); rc=$?
    if [ -n "$out" ]; then
      bad "HCL not canonically formatted (or parse error) in $(basename "$d"): $(echo "$out"|head -3|tr '\n' ' ')"; TFOK=0; fi
    ( cd "$d" && "$TF" init -backend=false -input=false >/dev/null 2>&1
      v=$("$TF" validate -no-color 2>&1); rc=$?
      [ $rc -ne 0 ] && { echo "  ✗ validate: $(echo "$v"|head -4|tr '\n' ' ')"; exit 1; } || exit 0 ) || TFOK=0
  done
  [ $TFOK -eq 1 ] && ok "generated HCL passes fmt -check + validate ($(basename "$TF"), 8 scenarios)" || FAIL=1
  rm -rf "$TD"
else
  skip "terraform/tofu not installed — generated HCL NOT validated (this is how the comma bug shipped)"
fi

hdr "3c · Scenario contract"
python3 bin/build_scenarios.py --check >/tmp/_scn.txt 2>&1
if [ $? -eq 0 ]; then
  ok "$(grep -o '[0-9]* scenarios valid.*' /tmp/_scn.txt || echo 'scenarios valid')"
  W=$(grep -c '^  warn' /tmp/_scn.txt || true); [ "${W:-0}" -gt 0 ] && skip "$W schema warning(s) — see build_scenarios.py --check"
else
  bad "scenario contract invalid: $(grep '^  ERROR' /tmp/_scn.txt | head -3 | tr '\n' ' ')"
fi
rm -f /tmp/_scn.txt

hdr "4 · Content packs"
python3 - <<'PY'
import json,glob,sys
bad=0
for f in glob.glob("data/**/*.json", recursive=True):
    try:
        d=json.load(open(f)); print(f"  ✓ {f}")
    except Exception as e: print(f"  ✗ {f}: {e}"); bad=1
sys.exit(bad)
PY
[ $? -eq 0 ] || bad "content packs"

hdr "5 · No junk in the ship inventory"
if find templates_tf -name ".terraform" -type d 2>/dev/null | grep -q .; then
  bad "templates_tf contains .terraform provider binaries — run: find templates_tf -name .terraform -type d -exec rm -rf {} +"
else ok "no terraform provider binaries"; fi
# SOURCE size, excluding dist/. The check exists to catch something large creeping into
# the tree — vendored provider binaries, a stray archive. dist/ is deliberate build
# output (the zipapp, the Windows exe, the share bundle) and is reported separately so a
# release artifact does not read as an accident.
SZ=$(du -sm --exclude=./dist --exclude=./build/.cache . 2>/dev/null | cut -f1)
if [ -z "$SZ" ]; then   # BSD du has no --exclude
  SZ=$(( $(du -sk . | cut -f1) / 1024 - $(du -sk dist 2>/dev/null | cut -f1 || echo 0) / 1024 \
        - $(du -sk build/.cache 2>/dev/null | cut -f1 || echo 0) / 1024 ))
fi
[ "${SZ:-0}" -lt 25 ] && ok "source size ${SZ}MB (<25MB, excluding dist/)" \
  || bad "source size ${SZ}MB — something large crept in"
DSZ=$(du -sm dist 2>/dev/null | cut -f1 || echo 0)
BIG=$(find dist -type f -size +2M 2>/dev/null | sed 's|^dist/||' | tr '\n' ' ')
ok "build output ${DSZ}MB in dist/: ${BIG:-none}"

hdr "5b · The zipapp ships every asset the app can ask for"
# The asset list used to be hardcoded, so static/index-light.html and the black logo were
# added to the repo and silently omitted from the shared build — which then 500'd on the
# light page while working perfectly from the source directory. A packaging gap cannot be
# reproduced where the code was written, so it has to be checked here.
python3 - <<'PYZ'
import os, sys, zipfile
have = set()
for root, _, files in os.walk("static"):
    for f in files:
        if not f.startswith("."):
            have.add(os.path.relpath(os.path.join(root, f)).replace(os.sep, "/"))
z = zipfile.ZipFile("dist/abstract-launchpad.pyz")
shipped = {n.split("launchpad_assets/", 1)[1].replace("__", "/")
           for n in z.namelist() if "launchpad_assets/static__" in n}
missing = sorted(have - shipped)
print(f"  {'✓' if not missing else '✗'} {len(have)} static file(s) on disk, "
      f"{len(shipped)} in the zipapp"
      + ("" if not missing else f" — MISSING {missing}"))
sys.exit(1 if missing else 0)
PYZ
[ $? -eq 0 ] || bad "the zipapp is missing static assets the app serves"

hdr "6 · End-to-end HTTP (folder + portable)"
python3 make_portable.py >/dev/null 2>&1 || bad "make_portable.py failed"
python3 - <<'PY'
import json,re,subprocess,time,socket,sys,os,tempfile,urllib.request,urllib.error
def free():
    s=socket.socket(); s.bind(("127.0.0.1",0)); p=s.getsockname()[1]; s.close(); return p
def hit(b,p,t=None,body=None):
    r=urllib.request.Request(b+p,data=json.dumps(body).encode() if body else None,
      headers={"Content-Type":"application/json",**({"X-Launchpad-Token":t} if t else {})})
    try:
        with urllib.request.urlopen(r,timeout=60) as x: return x.status,x.read()
    except urllib.error.HTTPError as e: return e.code,e.read()
bad=0
for mode,cmd,cwd in [("folder",[sys.executable,"launchpad.py"],os.getcwd()),
                     ("portable",[sys.executable,os.path.abspath("dist/abstract-launchpad.pyz")],tempfile.gettempdir())]:
    port=free(); pr=subprocess.Popen(cmd+["--port",str(port),"--no-open"],cwd=cwd,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); time.sleep(1.5)
    b=f"http://127.0.0.1:{port}"
    try:
        st,html=hit(b,"/"); html=html.decode()
        assert st==200 and "Abstract AWS Launchpad" in html, "page"
        tok=re.search(r'const TOKEN = "([^"]+)"',html).group(1)
        assert "LAUNCHPAD_TOKEN" not in tok, "token not injected"
        st,_=hit(b,"/api/bootstrap"); assert st==403, "token guard"
        st,r=hit(b,"/api/bootstrap",tok); c=json.loads(r)
        assert c["content"]["architecture-advisor"]["patterns"] and c["content"]["runbooks"], "content"
        st,r=hit(b,"/api/templates/generate",tok,{"kind":"all","scenario":"multisource","options":
            {"routing_mode":"direct","bucket":"acme-logs","dlq":True,
             "sources":[{"name":"cloudtrail","prefix":"AWSLogs/","suffix":".json.gz"}]}})
        # 4 deployment formats + the raw role JSON (README + trust + permission policy).
        # No Ansible for multisource: the playbook is single-source by contract.
        _f=[x["name"] for x in json.loads(r)["files"]] if st==200 else []
        assert st==200 and len(_f)==7, f"generate {st} {_f}"
        assert not any(n.endswith("abstract-role.yml") for n in _f), f"playbook must be absent {_f}"
        assert {"trust-policy.json","permission-policy.json"} <= set(_f), f"role JSON missing {_f}"
        st,r=hit(b,"/api/templates/generate",tok,{"kind":"cfn","scenario":"multisource","options":
            {"sources":[{"name":"a","prefix":"l/"},{"name":"b","prefix":"l/x/"}]}})
        assert st==422 and json.loads(r)["kind"]=="input", "guard 422"
        st,_=hit(b,"/api/ai/ask",tok,{"task":"ask","context":"x"}); assert st==400, "ai key guard"
        st,_=hit(b,"/assets/abstract-logo-white.svg"); assert st==200, "assets"
        st,_=hit(b,"/assets/../launchpad.py"); assert st in (403,404), "traversal"
        print(f"  ✓ {mode}: page, token guard, content, generate, input guard, ai guard, assets, traversal")
    except AssertionError as e:
        print(f"  ✗ {mode}: {e}"); bad=1
    finally: pr.terminate()
sys.exit(bad)
PY
[ $? -eq 0 ] || bad "end-to-end HTTP"

hdr "7 · End-to-end journeys"
python3 bin/test_journeys.py > /tmp/_jt.txt 2>&1
if [ $? -eq 0 ]; then
  ok "$(grep -o '[0-9]* passed · [0-9]* failed' /tmp/_jt.txt | tail -1)"
else
  bad "journey failures: $(grep -A20 '^Failures:' /tmp/_jt.txt | head -6 | tr '\n' ' ')"
fi
rm -f /tmp/_jt.txt

printf '\n'
if [ $FAIL -ne 0 ]; then
  printf '\033[31m  FAILURES ABOVE — do not ship\033[0m\n\n'
elif [ $SKIPPED -ne 0 ]; then
  # Not a pass. A skipped check is a check that did not run, and the reader cannot tell
  # the difference from the summary line alone — which is the whole failure mode.
  printf '\033[33m  PASSED, BUT %d CHECK(S) DID NOT RUN:\033[0m%b\n' "$SKIPPED" "$SKIPS"
  printf '\033[33m  Install the missing tooling before shipping, or accept the gap knowingly.\033[0m\n\n'
else
  printf '\033[32m  ALL CHECKS PASSED\033[0m\n\n'
fi
exit $FAIL
