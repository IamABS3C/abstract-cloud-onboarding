#!/usr/bin/env bash
# Option matrix, batch 3: every ARM opt-in value of the full solution template (each bool's non-default value and every
# allowed value of every enum, as option_matrix.py discovers them), run through the CLI as a what-if against the kept
# ACME test bed:  abstract-sentinel intake install --items solution --param solution.NAME=VALUE --what-if
# A what-if changes nothing in Azure or Abstract (a deploymentScript does not run in a what-if, so no key is read).
# Each value runs with its own copy of the settings file and its own report folder; four at a time.
#   bash tools/sentinel-solution/lab/r6/arm_matrix.sh <evidence number> [regex of options to run, default all]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
CLI="$REPO/tools/sentinel-solution/cli/lab"; EV="$REPO/tools/sentinel-solution/lab/evidence/$1-r6-cli-acme-arm-whatif.txt"
OUT="$CLI/runs/r6-cli-acme-arm"; mkdir -p "$OUT"
one() {
  local opt="$1" name val dir rc log
  name="${opt%%=*}"; val="${opt#*=}"; dir="$OUT/$RUN/${name}-${val:-empty}"; mkdir -p "$dir"
  cp "$CLI/runs/r6-cli-acme/settings.json" "$dir/settings.json"
  # The companion value a template check asks for (never a secret: keyVaultMode=Create would need the API key on the
  # command line, so it is not run).
  local extra=()
  case "$opt" in
    appMode=CreateWithScript) extra=(--param "solution.appManagedIdentityResourceId=$(az identity show -g abs-r6-cli-acme-12051704 -n abstract-sentinel-identity --query id -o tsv)") ;;
    keyVaultMode=Existing) extra=(--param "solution.keyVaultName=abs6cli6985d6") ;;
  esac
  (cd "$CLI" && /usr/local/microsoft/powershell/7/pwsh -NoProfile -File as.ps1 intake install --items solution --param "solution.$name=$val" ${extra[@]+"${extra[@]}"} \
    --what-if --engine cli --settings "$dir/settings.json" --report-dir "$dir" --no-update-check --no-color --non-interactive < /dev/null > "$dir/out.txt" 2>&1)
  rc=$?
  log="$(ls -t "$dir"/abstract-sentinel-*.log 2>/dev/null | head -1)"
  # What each stack's what-if was actually sent for this parameter, from the parameters JSON the tool logs per stack.
  local sent; sent="$(grep -E '^[0-9TZ:-]+ what-if abstract-sentinel-' "$log" | grep -oE "\"$name\":(\"[^\"]*\"|true|false|[0-9]+)" | sed "s/^\"$name\"://" | tr '\n' ',' | sed 's/,$//')"
  printf '%s\texit %s\tcreate %s\tmodify %s\tdelete %s\tignore %s\tsent %s\t%s\n' "arm:$opt" "$rc" \
    "$(grep -c '^ *Create ' "$dir/out.txt")" "$(grep -c '^ *Modify ' "$dir/out.txt")" "$(grep -ci '^ *Delete ' "$dir/out.txt")" \
    "$(grep -c '^ *Ignore ' "$dir/out.txt")" "${sent:-none}" "$(grep -E 'CHECK|FAIL|error' "$dir/out.txt" | grep -v 'nothing changed' | head -2 | tr '\n\t' '  ' | cut -c1-220)"
}
RUN="run-$(date -u +%H%M%S)"
export -f one; export CLI OUT RUN
{ echo "# abstract-sentinel round 6, batch 3: ARM opt-in values as what-ifs, ACME test bed abs-r6-cli-acme-12051704, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "# columns: option, CLI exit code, what-if Create / Modify / Delete / Ignore line counts shown, the value each stack was sent, first CHECK/FAIL line"; } >> "$EV"
python3 "$HERE/option_matrix.py" --list | sed -n 's/^arm://p' | grep -E -- "${2:-.}" | xargs -P 4 -I{} bash -c 'one "$@"' _ {} | sort >> "$EV"
echo "# finished $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$EV"
echo "wrote $EV"
