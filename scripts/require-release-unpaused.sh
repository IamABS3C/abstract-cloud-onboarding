#!/usr/bin/env bash
# Refuse to continue past this point while the repository is paused for a migration.
#
# `pnpm release` (scripts/release.sh) already checks RELEASE_PAUSED, but that check only
# protects people who remember to run `pnpm release` instead of deploying directly. Review
# finding I9: `pnpm deploy:infra`, `pnpm deploy:web` and `pnpm --filter @onboarding/infra run
# deploy` all reached `cdk deploy`/the web deploy script with no check at all. This script is
# the one guard every one of those routes calls first, so there is a single place to look and a
# single place to fix, instead of a check copy-pasted into each entry point.
#
# Resolves the repo root with git rather than assuming a relative path, because this script is
# invoked from more than one cwd: the repo root (the top-level `deploy:infra`/`deploy:web`
# scripts) and app/infra (its own `deploy`/`deploy-web` scripts, reached directly with
# `pnpm --filter @onboarding/infra run deploy`, bypassing the root scripts entirely).
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
if [ -f "$root/RELEASE_PAUSED" ]; then
  printf '\n  RELEASE STOPPED: %s\n  Remove RELEASE_PAUSED through a PR to release again.\n\n' \
    "$(cat "$root/RELEASE_PAUSED")" >&2
  exit 1
fi
