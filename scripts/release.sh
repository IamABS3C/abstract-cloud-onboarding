#!/usr/bin/env bash
# Release the Cloud Onboarding app: publish the public repo from this commit, build the catalog from
# template.yml, prove the public mirror is this commit, deploy the stack and the web app, then prove it end to end. Every step must succeed or nothing after it runs.
#
#   pnpm release
#
# It refuses to deploy anything that is not what main on GitHub is, with main's CI green,
# and it refuses to report success unless the end-to-end check ran and passed. Both were
# real failures: a release from a branch with a red check, and an "e2e 0 passed, 0 failed"
# that was an expired AWS session, not a pass.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

if [ -f RELEASE_PAUSED ]; then
  printf '\n  RELEASE STOPPED: %s\n  Remove RELEASE_PAUSED through a PR to release again.\n\n' "$(cat RELEASE_PAUSED)" >&2
  exit 1
fi

die()  { printf '\n  RELEASE STOPPED: %s\n\n' "$*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }

step "What is being released"
git fetch -q origin main
[ "$(git branch --show-current)" = main ] || die "not on main (on $(git branch --show-current))"
[ -z "$(git status --porcelain)" ] || die "the working tree has changes; commit them through a PR first"
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "local main is not origin/main; git pull first"
head=$(git rev-parse --short HEAD)
# Every run for the commit must be completed and green, and gate and templates must both be
# among them (scripts/ci-verdict.sh). Counting only completed runs read a running workflow as green.
ci=$(gh run list --branch main --commit "$(git rev-parse HEAD)" --limit 100 --json workflowName,status,conclusion \
       | scripts/ci-verdict.sh gate templates) || die "main's CI for $head is not green: $ci"
echo "    main $head, CI success"

step "Google documentation links"
# Every Google page the guides and templates link must still answer 200 and be the page reviewed. Fetched
# before anything public changes; only the failures are printed.
refs=$(mktemp)
if ! python3 tools/guides/check-references.py >"$refs" 2>&1; then
  grep -A3 '^FAIL' "$refs" >&2 || cat "$refs" >&2
  rm -f "$refs"
  die "a Google documentation link is dead or moved (tools/guides/check-references.py); fix tools/guides/references/google.json"
fi
echo "    $(tail -n1 "$refs")"
rm -f "$refs"

step "AWS session"
aws sts get-caller-identity --query Account --output text >/dev/null 2>&1 \
  || die "no AWS session. Run: aws sso login"
# The CLI can still read an SSO session the SDK in cdk/tsx rejects as expired, so hand the
# SDK the CLI's current credentials rather than let it fail halfway through.
eval "$(aws configure export-credentials --format env)" || die "could not export AWS credentials; run: aws sso login"
echo "    account $(aws sts get-caller-identity --query Account --output text)"

step "The Launch Stack bucket may be public"
# Before publishing: every check that can stop the release runs before anything public changes.
acct=$(aws sts get-caller-identity --query Account --output text)
# Fails closed: a lookup that errors is a stop, not "allowed" (scripts/public-bucket-preflight.sh).
bpa=$(bash scripts/public-bucket-preflight.sh "$acct") || die "$bpa"
echo "    $bpa"

step "Public repo"
# Publish first, so one command ships. publish-mirror.sh refuses anything but this clean main and
# says so when the public repo already matches. verify-public below then waits out GitHub's raw
# cache (about five minutes) before anything is deployed.
bash scripts/publish-mirror.sh --push \
  || die "the public repo could not be published from main $head (see above)"

step "Catalog"
bash scripts/venv-python.sh -m tools.templates catalog --verify-public \
  || die "the catalog did not build, or the public repo still is not this commit after the wait (see above)"

step "Stack"
pnpm --filter @onboarding/infra run deploy

step "Web app"
pnpm --filter @onboarding/infra run deploy-web

step "End to end"
log=$(mktemp)
if ! pnpm --filter @onboarding/infra run e2e 2>&1 | tee "$log"; then die "the end-to-end check failed (see above)"; fi
passes=$(grep -c '^PASS' "$log" || true)
fails=$(grep -c 'FAIL' "$log" || true)
rm -f "$log"
[ "$fails" -eq 0 ] || die "the end-to-end check reported $fails failure(s)"
[ "$passes" -ge 17 ] || die "the end-to-end check reported only $passes passing check(s); expected at least 17"

printf '\n  RELEASED main %s: %s end-to-end checks passed.\n\n' "$head" "$passes"
