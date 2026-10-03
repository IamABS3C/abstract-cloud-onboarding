# Review — Cross-platform + packaging reality

Target: `/Users/mherbert/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad`
Reviewer run: 2026-07-28, macOS 25.5 / CPython 3.14.6.
Everything below was reproduced by running code, not by reading. Line numbers re-pinned
immediately before writing (`launchpad.py` was 2332 lines; a concurrent session grew it from
2304 mid-review, so line refs were verified twice).

---

## Method

- Built `dist/abstract-launchpad.pyz` with `make_portable.py` and inspected the archive.
- Ran the `.pyz` from `…/scratchpad/spacé test dir/` (space + non-ASCII path) — `HTTP 200`,
  token injected. **Negative result, no finding.**
- AST scan of `launchpad.py`, `make_portable.py`, `bin/build_scenarios.py`, `bin/ingest_runbook.py`
  for post-3.8 syntax (match, PEP-585/604 annotations, dict-merge `|`, `removeprefix/suffix`,
  `functools.cache`, `zoneinfo`, `graphlib`, `tomllib`). **Zero hits — the README's "Python 3.8+"
  syntax claim holds.** (Script kept at
  `/private/tmp/claude-501/…/scratchpad/py38.py`.)
- Ran the live server with `PATH=/nonexistent` to emulate "no bash" (Windows).
- Monkey-patched `builtins.open` to force `encoding="cp1252"` to emulate Windows locale I/O.
- Generated all 5 artifact kinds × 7 scenarios and scanned for non-ASCII / codec failure.
- `bash -n` + `compile()` on the emitted CLI script and its embedded heredocs.
- Reproduced a `make_portable.py` asset-name collision by adding two real files.

---

## Findings

### P1 — `run_validators` crashes the request when `bash` is absent (every Windows box)
`launchpad.py:1493` — `subprocess.run(["bash","-n",fp], …)`. The route at `:2240-2245` only
catches `subprocess.TimeoutExpired`, so `FileNotFoundError` escapes `do_POST`.

Reproduced (server started with `PATH=/nonexistent`):

```
yaml: (200, b'{"results": [...]}')
bash: ('EXC', "RemoteDisconnected('Remote end closed connection without response')")
...
File "launchpad.py", line 1493, in run_validators
  p = subprocess.run(["bash", "-n", fp], …)
FileNotFoundError: [Errno 2] No such file or directory: 'bash'
```

`static/index.html:866` (`devValidate`) posts `lang: f.lang` — the generated `abstract-onboard.sh`
carries `lang:"bash"`, so a Windows/locked-down user who selects the CLI file and clicks
"Validate locally" gets a dropped connection and no message. README:84 advertises `bash -n` as a
rung of the ladder.

Fix: guard with `shutil.which("bash")` and `add("bash -n", True, "bash not available — skipped")`,
and widen the route's `except` to `(subprocess.TimeoutExpired, OSError, UnicodeEncodeError)`.

### P2 — every generated artifact contains non-ASCII; validator/deploy write in locale encoding
`launchpad.py:1451-1452` (`open(fp, "w")`) and `:1986` (`NamedTemporaryFile("w", …)`) — no
`encoding=`. On Windows these use the ANSI code page.

All 35 generated artifacts contain `—` (U+2014); every `gen_ansible` output also contains
`→` (U+2192):

```
cp1252: '→' FAILS      cp932: '—' FAILS      cp437: '—' FAILS, '→' FAILS
cp1251: '→' FAILS      cp850: '—' FAILS      cp1250: '→' FAILS
```

Reproduced with `open` forced to cp1252:

```
run_validators RAISED: UnicodeEncodeError 'charmap' codec can't encode
  character '→' in position 2581
deploy tempfile cp1252: ok
deploy tempfile cp932: RAISED UnicodeEncodeError '—' illegal multibyte sequence
deploy tempfile cp437: RAISED UnicodeEncodeError '—'
```

- Validate path (`:1451`): same uncaught-exception → dropped connection as P1, on **US-English**
  Windows, for the Ansible playbook.
- Deploy path (`:1986`): caught by `except Exception` at `:2040`, so the job is marked failed —
  but the user sees `error: 'charmap' codec can't encode character '—'` instead of a deploy,
  on any cp932/cp437/cp850 Windows.
- Secondary: if the write raises inside the `with`, `tpl` at `:1987` is never bound and the
  `finally` at `:2046` raises `UnboundLocalError` (only `OSError` is caught) — verified:
  `ESCAPED from finally: UnboundLocalError cannot access local variable 'tpl'`. The temp file
  also leaks (`delete=False`).

Fix: `encoding="utf-8", newline="\n"` on both; initialise `tpl = None` before the `with` and
guard the unlink.

### P3 — generated CLI script dies at step 3: the emitted Python heredoc is syntactically invalid
`launchpad.py:1194`. The line is `f'…"aws:SourceArn":"arn:'  "$PARTITION"  ':s3:::{b}"}},…'` —
three concatenated literals where **only the first is an f-string**. The trailing fragment is a
plain string, so its `{b}` is emitted literally and its doubled `}}` braces are never collapsed.

Generated output (`gen_cli("s3-existing", {"bucket":"my-bkt", …})`):

```python
policy={"Version":"2012-10-17","Statement":[{…"Condition":{"ArnLike":{"aws:SourceArn":"arn:$PARTITION:s3:::{b}"}},"StringEquals":{{"aws:SourceAccount":"$ACCT"}}}}}}]}}
```

`compile()` on the extracted heredoc:

```
=== block 0 ===
  SyntaxError line 2: closing parenthesis '}' does not match opening parenthesis '['
=== block 1 ===  python syntax OK
=== block 2 ===  python syntax OK
```

`bash -n` passes (heredoc bodies aren't parsed), so nothing in `bin/verify.sh` catches it — and
verify.sh never runs `bash -n` on `gen_cli` output at all. With `set -Eeuo pipefail` at the top of
the script, the `python3` inside `$( … )` exits non-zero and the whole run aborts at step 3: no
queue policy, so S3 can never publish to the queue.

Note the *content* is wrong too even after the syntax is fixed: `StringEquals` is emitted as a
sibling of `Condition` rather than a member of it, so `aws:SourceAccount` would be ignored.

### P4 — `$BUCKET` is never substituted in the generated CLI (latent behind P3)
`launchpad.py:1200-1201`:

```python
"python3 - \"$BUCKET\" \"$QUEUE_ARN\" \"" + o.get("prefix","") + "\" \"" + o.get("suffix","") + "\" <<'PYEOF'"
.replace("$BUCKET", b),
```

Method-call binds tighter than `+`, so `.replace()` applies only to the final literal
`"\" <<'PYEOF'"` — `$BUCKET` survives verbatim. Generated line:

```
python3 - "$BUCKET" "$QUEUE_ARN" "AWSLogs/" ".gz" <<'PYEOF'
```

`BUCKET` is never assigned anywhere in the script. Under `set -u`:

```
$ bash -c 'set -Eeuo pipefail; python3 - "$BUCKET" x y z <<EOF … EOF'
bash: BUCKET: unbound variable
```

This is *latent* today because P3 aborts the script first; fix P3 alone and this becomes the next
failure — the read-merge-write notification step (the generator's headline feature) never runs.

Fix: parenthesise, or build the line as an f-string.

### P5 — `${data.aws_partition.cur.partition}` leaks from Terraform interpolation into the CLI's IAM policy
`launchpad.py:1214-1215` strips only `${data.aws_caller_identity.me.account_id}` and
`${data.aws_region.cur.name}` out of `_perms_json()`, not the partition token added at `:1086`.
Generated `perms.json`:

```json
"Resource": "arn:${data.aws_partition.cur.partition}:s3:::my-bkt"
```

It sits inside a quoted heredoc (`<<'EOF'`) so bash does not expand it; the literal reaches
`aws iam put-role-policy --policy-document file://perms.json`, which rejects it
(`MalformedPolicyDocument`). Same emitted file also carries `"Resource": "<SQS_QUEUE_ARN>"` for the
`ConsumeTheNotificationQueue` statement even though `$QUEUE_ARN` was computed two steps earlier —
so even a hand-patched partition leaves the role unable to `sqs:ReceiveMessage`.

Fix: add `.replace("${data.aws_partition.cur.partition}", "$PARTITION")` and thread `$QUEUE_ARN`
into the perms document (or emit it via the same `python3` heredoc pattern used for the handoff).

### P6 — `gen_crossaccount_policies` hardcodes `arn:aws:` — breaks GovCloud/China, and verify.sh's partition gate does not cover it
`launchpad.py:802`, `:815` (and one more in the emitted bucket policy) — three `arn:aws:`
literals. Verified:

```
crossaccount file: crossaccount-policies.txt | hardcoded arn:aws: count = 3
  L29: "Resource": "arn:aws:s3:::b"
  L38: "Resource": "arn:aws:s3:::b/*"
  L59: "aws:SourceArn": "arn:aws:s3:::b"
```

`bin/verify.sh:107-111` asserts "partition-aware ARNs" but iterates only
`["s3-new","s3-existing","cloudwatch-logs","cloudwatch-metrics","kinesis","sqs"]` over
`gen_cfn`/`gen_tf` — `crossaccount` and `gen_crossaccount_policies` are outside the loop, so the
gate reports a clean pass. In `aws-us-gov`/`aws-cn` the bucket policy is rejected and the identity
policy silently grants nothing (no matching resource), which is exactly the
"Allow in BOTH policies" trap the file's own docstring at `:722` warns about.

### P7 — README's launch command does not exist on stock Windows
`README.md:8-9` and `:14`:

```
python3 launchpad.py
python3 dist/abstract-launchpad.pyz
… Python 3.8+, macOS/Linux/Windows.
```

On Windows there is no `python3` executable: python.org installs `python.exe` + the `py` launcher,
and Windows 10/11 ship a `python3.exe` App-Execution-Alias that **opens the Microsoft Store**
rather than running anything. This is the literal first command a Windows customer types, and it
either errors (`'python3' is not recognized`) or silently launches the Store. The zipapp's own
shebang (`make_portable.py:62`, `interpreter="/usr/bin/env python3"`) is inert on Windows, which is
fine — the docs are the defect.

Fix: `py -3 dist\abstract-launchpad.pyz` (Windows) alongside the POSIX line, and drop the
non-existent-on-Windows `python3` from the Windows claim.

### P8 — `make_portable.py` flattens asset paths and silently loses a file on collision
`make_portable.py:53` — `shutil.copy(src, os.path.join(pkg, rel.replace("/", "__")))`.
`data/runbooks/x.json` and `data/runbooks__x.json` map to the same embedded name; `shutil.copy`
overwrites without warning. Reproduced by creating both:

```
embedded names: ['launchpad_assets/data__runbooks__demo.json']
  -> b'{"COLLIDE":"flat"}'          # the nested runbook's content is gone
manifest: {'data': [… 'data/runbooks/demo.json', 'data/runbooks__demo.json' …]}
```

The manifest lists **two** entries pointing at **one** blob, so `load_content()` (`:114-138`)
happily registers a runbook whose body is the other file's. README:58-60 explicitly advertises
"edit or add `data/*.json` … then re-run `make_portable.py`" as the no-code extension point, so
this is reachable by the documented workflow, and it fails silently only in the `.pyz` — folder
mode is correct, so it's invisible until a customer runs the portable build.

Second failure mode in the same extension point: `launchpad.py:137` keys non-runbook packs by the
raw `os.path.relpath` result. A nested pack such as `data/patterns/foo.json` becomes key
`patterns/foo` on macOS/Linux but `patterns\foo` on Windows (the `os.sep`→`/` normalisation at
`:127` and `:134` is applied for the read and the runbook test, but not for the key). Latent —
no nested non-runbook dir exists today.

Fix: `rel.replace("/", " ")`-style unambiguous encoding or a real `zipfile` write preserving
paths; and normalise the key at `:137` the same way `:127` already does.

### P9 — "Local tools" install commands are Homebrew-only on all platforms
`launchpad.py:2272, 2275, 2279, 2283` — `"cmd": "brew install awscli" / "terraform" /
"cloudformation-guard" / "tflint"`, returned unconditionally from `preflight()` and rendered by
`setTools()` (`static/index.html:1834+`) next to a per-tool row. The same dict already reports
`sys.platform` (`:2286`), so the platform is known and ignored. A Windows or Linux customer copies
a command that cannot work (`brew: command not found`). `pip install cfn-lint` / `pip install
checkov` are fine everywhere.

Fix: branch on `sys.platform` (`winget install Amazon.AWSCLI` / `choco install awscli`,
`apt`/`dnf`, `brew`), or show only the `install` URL when not darwin.

---

## Checked, no finding (recorded so it isn't re-litigated)

- **Python 3.8 syntax** — AST scan clean across all four modules. Claim holds.
- **`.pyz` from a path with spaces + non-ASCII** — ran clean from `spacé test dir/`, HTTP 200,
  token injected.
- **`read_asset` path guard** (`:92-93`, `fp.startswith(HERE)` without a separator) — a sibling
  directory sharing the prefix would pass, but the only caller that takes user input
  (`do_GET`, `/assets/…`) rejects any `rel` containing `..` before the call, and `urlparse().path`
  does not percent-decode, so `..%2f` is also blocked. Not reachable; dropped.
- **`allow_reuse_address`** — CPython sets `SO_REUSEADDR` unconditionally (confirmed in
  `socketserver.TCPServer.server_bind`), which on Windows permits a same-user process to rebind the
  port. Cannot demonstrate from macOS and the threat model is already-local code execution;
  dropped per the "if you cannot demonstrate it, drop it" rule.
- **Keyboard shortcuts** — `static/index.html:512-514` uses `(e.metaKey||e.ctrlKey)`; works on
  Windows/Linux. Only the `⌘K`/`⌘J` labels are Mac-flavoured (cosmetic).
- **Downloads / line endings** — `dl()` (`static/index.html:417`) writes a `Blob` (UTF-8, LF). No
  CRLF corruption of generated `.sh`. Browsers sanitise the `/` in
  `.github/workflows/abstract-onboarding.yml` into a flat filename on every OS equally.
- **`bin/verify.sh` `/tmp` paths** — dev-only gate, never shipped to a customer.
- **`bin/build_scenarios.py:301-302`** — `open(OUT,"w")` + `ensure_ascii=False` would fail on a
  non-UTF-8 Windows locale, but it is a build-time authoring tool, not customer-run.
