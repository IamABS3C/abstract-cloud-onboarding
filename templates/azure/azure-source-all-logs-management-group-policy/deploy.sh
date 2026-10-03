#!/usr/bin/env bash
# Preview with what-if, then deploy with --yes. Parameters come from parameters.example.json
# (copy it and edit, or pass --parameters key=value after the scope arguments).
# Assigning the policies is only the first of three steps: the assignment identities still need
# Event Hubs Data Owner on the namespace, and existing resources need a remediation task.
# scripts/deploy-log-streams.sh does assign + grant + remediate in one go (-a All).
set -euo pipefail
cd "$(dirname "$0")"
MODE=what-if; ARGS=()
for a in "$@"; do [ "$a" = "--yes" ] && MODE=create || ARGS+=("$a"); done
az deployment mg "$MODE" --management-group-id "${ARGS[0]:?management group id}" --location "${ARGS[1]:?location}" \
  --template-file azuredeploy.json --parameters @parameters.example.json "${ARGS[@]:2}"
