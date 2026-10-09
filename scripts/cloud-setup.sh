#!/usr/bin/env bash
# Prepare a Claude Code cloud session (claude.ai/code) to build and test this repo.
# Run by the SessionStart hook in .claude/settings.json only when CLAUDE_CODE_REMOTE=true; safe to
# run again. It installs what the tests need: the Python tools, the app's packages and shellcheck.
# The full lint toolchain (cfn-guard, bicep, ARM-TTK, terraform, tflint) stays in CI, where the
# dev container pins it; tests that need a missing tool skip themselves.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 0
log() { printf 'cloud-setup: %s\n' "$*"; }

if bash scripts/venv-python.sh -c 'import yaml, jsonschema, hcl2' >/dev/null 2>&1; then
  log "python tools ready (.venv)"
else
  log "python tools FAILED to install: check network access to pypi.org"
fi

if command -v pnpm >/dev/null 2>&1; then
  if pnpm install --frozen-lockfile --prefer-offline >/dev/null 2>&1; then log "app packages ready"
  else log "pnpm install FAILED: check network access to registry.npmjs.org"; fi
else
  log "pnpm not found: app tests will not run"
fi

if ! command -v shellcheck >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    if { sudo -n apt-get install -y -qq shellcheck || apt-get install -y -qq shellcheck; } >/dev/null 2>&1; then
      log "shellcheck installed"
    else
      log "shellcheck not installed: shell lint will not run"
    fi
  fi
fi
exit 0
