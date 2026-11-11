#!/usr/bin/env bash
# Print every tool and its version; with --check LOCK, exit 1 if any is missing or differs.
set -uo pipefail
v() { "$@" 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -1; }
declare -a rows=(
  "terraform $(v terraform version)"
  "tflint $(v tflint --version)"
  "bicep $(v az bicep version)"
  "az $(az version --query '"azure-cli"' -o tsv 2>/dev/null)"
  "pwsh $(v pwsh --version)"
  "arm-ttk $(git -C /opt/arm-ttk rev-parse --short HEAD 2>/dev/null)"
  "aws $(v aws --version)"
  "cfn-lint $(v cfn-lint --version)"
  "cfn-guard $(v cfn-guard --version)"
  "gcloud $(v gcloud version)"
  "shellcheck $(shellcheck --version 2>/dev/null | sed -n 's/^version: //p')"
  "pdftotext $(pdftotext -v 2>&1 | sed -n 's/^pdftotext version //p')"
  "node $(v node --version)"
  "pnpm $(v pnpm --version)"
  "python $(v python3 --version)"
)
out=$(printf '%s\n' "${rows[@]}")
echo "$out"
missing=$(echo "$out" | awk 'NF<2 {print $1}')
[ -z "$missing" ] || { echo "MISSING: $missing" >&2; exit 1; }
if [ "${1:-}" = "--check" ]; then
  diff <(echo "$out") "$2" >&2 || { echo "tool versions differ from $2" >&2; exit 1; }
fi
