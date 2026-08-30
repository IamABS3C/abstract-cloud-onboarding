#!/usr/bin/env bash
# Prove the export gate is ARMED, not merely green.
# Each canary must be REFUSED; a clean tree must PASS.
set -u
M="$HOME/Documents/GitHub/abstract-cloud-onboarding"
RT="$(mktemp -d)"
cd "$M" || exit 1
export LEAK_NAME_PATTERNS='canarycorp|acmedemo'
fails=0

canary() {
  local desc="$1" path="$2" body="$3"
  mkdir -p "$(dirname "$M/$path")"
  printf '%s' "$body" > "$M/$path"
  if bash export/build-public.sh --out "$RT/ct" >/tmp/ct.log 2>&1; then
    printf '  NOT BLOCKED  %s\n' "$desc"; fails=1
  else
    printf '  blocked      %-26s [%s]\n' "$desc" \
      "$(grep -m1 'FAIL:' /tmp/ct.log | sed 's/.*FAIL: //')"
  fi
  rm -f "$M/$path"; rm -rf "$RT/ct"
}

echo "=== canaries — each MUST be refused"
canary "restricted-name .md"  "corpus/aws/_canary.md"   'Rolled out for canarycorp last quarter.'
canary "restricted-name .svg" "assets/_canary.svg"      '<svg><text>canarycorp</text></svg>'
canary "private key"          "corpus/aws/_canary.md"   '-----BEGIN RSA PRIVATE KEY-----
NOTAREALKEY
-----END RSA PRIVATE KEY-----'
canary "service-account json" "corpus/aws/_canary.json" '{"type": "service_account", "project_id": "x"}'
canary "slack token"          "corpus/aws/_canary.md"   'token: xoxb-0000000000-aaaaaaaaaaaa'
canary "local path in .svg"   "assets/_canary.svg"      '<svg><text>/Users/someone/private/notes.txt</text></svg>'
# .md is SCRUBBED (the id is rewritten before the gate runs), so the canary must sit
# in an unscrubbed type or it tests nothing. The scrub half is asserted separately.
canary "abstract acct id"     "assets/_canary.svg"      '<svg><text>027053844615</text></svg>'
echo

echo "=== a restricted name hidden AFTER a base64 blob must still be caught"
printf 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==\n\nDeployed for canarycorp.\n' \
  > "$M/corpus/aws/_canary.md"
if bash export/build-public.sh --out "$RT/b64" >/tmp/b64.log 2>&1; then
  echo "  NOT BLOCKED — base64 stripping over-reached"; fails=1
else
  echo "  blocked      base64-adjacent name  [$(grep -m1 'FAIL:' /tmp/b64.log | sed 's/.*FAIL: //')]"
fi
rm -f "$M/corpus/aws/_canary.md"; rm -rf "$RT/b64"
echo

echo "=== a clean tree must PASS"
if bash export/build-public.sh --out "$RT/clean" >/tmp/cl.log 2>&1; then
  echo "  passed: $(find "$RT/clean" -type f | wc -l | tr -d ' ') files"
else
  echo "  FALSE POSITIVE — clean tree refused:"
  grep 'FAIL:' -A2 /tmp/cl.log | head -6 | sed 's/^/     /'
  fails=1
fi
echo

echo "=== no canary residue"
if git status --porcelain | grep -qi canary; then
  echo "  LEFTOVERS:"; git status --porcelain | grep -i canary | sed 's/^/     /'; fails=1
else
  echo "  clean"
fi

rm -rf "$RT"
echo
echo "=== overall: $([ "$fails" = 0 ] && echo PASS || echo FAIL)"
exit "$fails"
