#!/usr/bin/env bash
# Decide whether one commit's CI is green, from `gh run list --json workflowName,status,conclusion`
# on stdin. Green means every expected workflow ran, every run for the commit has completed, and
# every run succeeded. Prints "success" and exits 0, or prints the reason and exits 1.
#
#   gh run list --commit <sha> --json workflowName,status,conclusion | scripts/ci-verdict.sh gate templates
#
# release.sh used to look only at completed runs, so a commit read as green while a workflow was
# still running, and a workflow that never ran could not make it red. Kept apart from release.sh
# so the decision is tested on canned JSON without GitHub.
set -euo pipefail

[ $# -gt 0 ] || { echo "usage: ci-verdict.sh <expected workflow name>..." >&2; exit 2; }
want="$(printf '%s\n' "$@" | jq -R . | jq -sc .)"

verdict="$(jq -r --argjson want "$want" '
  if type != "array" then "unreadable: gh run list did not return a list"
  elif length == 0 then "no CI runs for this commit"
  elif any(.[]; .status != "completed") then
    "CI still running: " + ([.[] | select(.status != "completed") | .workflowName // "unnamed"] | unique | join(", "))
  elif ($want - [.[].workflowName] | length) > 0 then
    "expected workflow(s) did not run: " + ($want - [.[].workflowName] | join(", "))
  elif any(.[]; .conclusion != "success") then
    "not success: " + ([.[] | select(.conclusion != "success") | "\(.workflowName)=\(.conclusion)"] | unique | join(", "))
  else "success" end')"

echo "$verdict"
[ "$verdict" = success ]
