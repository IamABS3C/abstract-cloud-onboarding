#!/usr/bin/env bash
# Round 6 real-key run of abstract-sentinel through one engine and one Abstract tenant, against a NEW scratch resource group.
#   bash tools/sentinel-solution/cli/lab/run_r6.sh <cli|az> <acme|qa1> <first evidence number> <phase>
# Phases, in order: build (settings, workspace, Key Vault, app, intake, rule), abstract (key into Key Vault, destination
# create and read back), playbooks (connector, the three playbooks, the opt-in automation grant, automation rules),
# tests (Enrich; Verdict on each insight; Tune at Source), poller (API connector and Diagnose), remove (everything this run
# made, the destination last read back as gone).
# The tenant's API key is read from the macOS keychain into the tool's environment for one command at a time; the tool reads
# it once, stores it in the scratch Key Vault, and drops it. It is never printed or written. No Abstract rule is deleted.
# shellcheck disable=SC1090,SC2012  # the state file is written by this script; run records are named by this tool
set -uo pipefail
export ABSTRACT_SENTINEL_PROTECTED_GROUPS="${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}"
ENGINE="$1"; TENANT="$2"; N="$3"; PHASE="${4:-all}"
case "$TENANT" in
  acme|acme2|acme3) VA=k5ZkaL1zrx; BASEURL=https://api.abstractsecurity.app; KEYACCT=profile:acme:api_key; INSIGHTS="7UC6Ef8Pc9 xbeBOuj6S5 T608WA59Nz" ;;
  qa1) VA=IXu3wzoGTW; BASEURL=https://api.qa1.abstractsecurity.dev; KEYACCT=profile:QA:api_key; INSIGHTS="${QA1_INSIGHTS:-}" ;;
  *) echo "tenant is acme or qa1"; exit 2 ;;
esac
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
EV="$REPO/tools/sentinel-solution/lab/evidence"
PWSH=/usr/local/microsoft/powershell/7/pwsh
STATE="$HERE/state-r6-$ENGINE-$TENANT.env"     # names only, no secret
[ -f "$STATE" ] && . "$STATE"
if [ -z "${RG:-}" ]; then
  STAMP="$(date -u +%m%d%H%M)"
  RG="abs-r6-$ENGINE-$TENANT-$STAMP"; WS="abs-r6-$ENGINE-$TENANT-ws"; KV="abs6$ENGINE$(openssl rand -hex 3)"
  RUNS="$HERE/runs/r6-$ENGINE-$TENANT"; SET="$RUNS/settings.json"
  printf 'RG=%s\nWS=%s\nKV=%s\nSET=%s\nRUNS=%s\n' "$RG" "$WS" "$KV" "$SET" "$RUNS" > "$STATE"
fi
mkdir -p "$RUNS"
[ "$RG" != "abstract-sentinel-solution-lab" ] || { echo "read-only group"; exit 1; }
as() {
  if [ "$ENGINE" = az ]; then "$PWSH" -NoProfile -File "$HERE/azps-login.ps1" >/dev/null 2>&1; fi
  "$PWSH" -NoProfile -File "$HERE/as.ps1" "$@" --engine "$ENGINE" --settings "$SET" --report-dir "$RUNS" --no-update-check --no-color --non-interactive
}
step() {  # step NUMBER NAME -- command...   (a command starting KEY: gets the tenant's API key for that one run)
  local num="$1" name="$2"; shift 3
  local f; f="$EV/$num-r6-$ENGINE-$TENANT-$name.txt"
  { echo "# abstract-sentinel round 6, engine $ENGINE, tenant $TENANT ($VA), $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo "# resource group $RG (scratch), workspace $WS"; } >> "$f"
  for cmd in "$@"; do
    echo "" >> "$f"; echo "\$ abstract-sentinel $cmd" >> "$f"
    local before; before="$(ls "$RUNS"/abstract-sentinel-*.json 2>/dev/null | wc -l)"
    if [[ "$cmd" == KEY:* ]]; then
      cmd="${cmd#KEY:}"
      # shellcheck disable=SC2086
      ABSTRACT_API_KEY="$(security find-generic-password -s abstract-integrations-lab -a "$KEYACCT" -w)" as $cmd < /dev/null >> "$f" 2>&1; rc=$?
    else
      # shellcheck disable=SC2086
      as $cmd < /dev/null >> "$f" 2>&1; rc=$?
    fi
    echo "# exit code $rc" >> "$f"
    local rec; rec="$(ls -t "$RUNS"/abstract-sentinel-*.json 2>/dev/null | head -1)"
    if [ -n "$rec" ] && [ "$(ls "$RUNS"/abstract-sentinel-*.json | wc -l)" -gt "$before" ]; then
      echo "# run record $(basename "$rec"):" >> "$f"
      python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({k:d.get(k) for k in ("engine","command","exitCode","steps","created","removed")}, indent=1))' "$rec" >> "$f"
    fi
  done
  echo "wrote $f"
}
n() { printf '%03d' $((N + $1)); }
case "$PHASE" in
build)
  step "$(n 0)" build -- \
    "settings new --resource-group $RG --workspace $WS --location eastus --key-vault $KV --vendors okta --vendor-account $VA --destination-name abstract-sentinel-r6-$ENGINE-$RG --app-name abs-r6-$ENGINE-$TENANT-app --inactive --grant-automation-role --yes"
  python3 - "$SET" "$BASEURL" <<'PY'
import json, sys
p, url = sys.argv[1], sys.argv[2]
d = json.load(open(p)); d["abstract"]["baseUrl"] = url; json.dump(d, open(p, "w"), indent=2)
PY
  step "$(n 0)" build -- \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "playbooks install --items keyvault --yes" \
    "identity install --items app --yes" \
    "intake install --items intake --yes" \
    "deploy --items parser,rule-finding --yes"
  ;;
abstract)
  step "$(n 1)" abstract -- \
    "KEY:abstract install --items abstract-key --yes" \
    "KEY:abstract status" \
    "KEY:abstract install --items destination --yes" \
    "KEY:abstract status"
  ;;
playbooks)
  step "$(n 2)" playbooks -- \
    "playbooks install --items playbook-connector,playbook-enrich,playbook-verdict,playbook-tune --yes" \
    "playbooks install --items automation-grant --yes" \
    "playbooks install --items automation-rules --yes" \
    "playbooks status"
  ;;
tests)
  step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Enrich-Incident --yes"
  for i in $INSIGHTS; do step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Verdict --insight $i --yes"; done
  first="${INSIGHTS%% *}"
  if [ -n "$first" ]; then step "$(n 3)" playbook-tests -- "playbooks test --playbook Abstract-Tune-At-Source --insight $first --src-ip 203.0.113.10 --yes"; fi
  ;;
retest)
  # After the test fixes of 2026-12-05: Verdict on the first insight again, and Tune at Source on a false positive.
  first="${INSIGHTS%% *}"
  [ -n "$first" ] && step "$(n 3)" playbook-tests -- \
    "playbooks test --playbook Abstract-Verdict --insight $first --yes" \
    "playbooks test --playbook Abstract-Tune-At-Source --insight $first --src-ip 203.0.113.10 --yes"
  ;;
tune)
  # Matt's decision (relayed 2026-12-05): Tune at Source once more on ACME; the filter it leaves is KEPT, applied to no rules.
  first="${INSIGHTS%% *}"
  step "$(n 0)" tune-at-source -- "playbooks test --playbook Abstract-Tune-At-Source --insight $first --src-ip 203.0.113.10 --yes"
  ;;
m-disc)
  # Option matrix, batch 5: Discovery run inside Azure, on the test bed's group. --subscription-reader no keeps every role
  # it grants inside the scratch group (a subscription-wide Reader could not be taken back in a no-delete round).
  step "$(n 0)" matrix-discovery-azure -- \
    "discovery deploy --subscription-reader no --yes" "discovery report" \
    "--action check --log $RUNS-flags/legacy-log.log"
  ;;
m-legacy)
  # Option matrix, batch 6: the old menus' --content and --playbooks, which only take effect with --action (a preview).
  step "$(n 0)" matrix-legacy -- "--action deploy --what-if-only --content parser,analytics-rules --playbooks no"
  ;;
poller)
  step "$(n 4)" poller-and-diagnose -- \
    "intake install --items api-connector --yes" \
    "intake status --items api-connector" \
    "diagnose"
  ;;
m-read)
  # Option matrix, batch 1: every command that reads or reports (no change in Azure or Abstract).
  cmds=("setup status" "setup install --yes" "settings show" "settings save" "settings export-arm --out $RUNS/exported.parameters.json"
        "settings import-arm --file $RUNS/exported.parameters.json --yes" "identity status" "workspace status" "intake status" "content status"
        "playbooks status" "KEY:abstract status" "KEY:abstract fields" "discovery status" "versions" "routing" "diagnose --defender" "bundle"
        "reports" "update --check" "list items" "list sections" "list vendors" "list families" "version" "help" "status --items intake,content"
        "diagnose --verbose" "diagnose --debug" "diagnose --transcript" "versions --banner compact" "versions --banner full" "intake install --items intake --what-if")
  for k in tenant subscription resource-group workspace sentinel dce dcr keyvault app service-principal managed-identity logic-app api-connection event-hub; do
    cmds+=("browse $k")
  done
  step "$(n 0)" matrix-read -- "${cmds[@]}"
  ;;
m-items)
  # Option matrix, batch 2: install (or re-install) every item over the kept workspace; nothing is removed.
  V="vendor-okta,vendor-csl-cef,vendor-csl-acs,vendor-syslog,vendor-aws-cloudtrail,vendor-crowdstrike-hosts,vendor-asim-alert,vendor-asim-dhcp,vendor-asim-user-management,vendor-windows-securityevent,vendor-crowdstrike-fdr,vendor-aws-vpcflow,vendor-zscaler-nss-web,vendor-syslog-appliances,vendor-cisco-umbrella"
  F="family-csl,family-syslog,family-windows,family-cloud,family-endpoint,family-saas"
  R="rule-high-or-critical,rule-repeated-auth-failures,rule-finding,rule-data-stopped,rule-new-source,rule-ingestion-errors"
  H="hunt-rare-product,hunt-high-risk-identities,hunt-daily-value-summary,hunt-sources-only-in-abstract-table"
  W="workbook,workbook-operations,workbook-detection-response,workbook-cost-value,workbook-assessment"
  HUB="hub-okta,hub-crowdstrike-hosts,hub-csl-cef,hub-csl-acs,hub-syslog,hub-aws-cloudtrail,hub-windows-securityevent,hub-crowdstrike-fdr,hub-aws-vpcflow,hub-zscaler-nss-web,hub-syslog-appliances,hub-cisco-umbrella"
  step "$(n 0)" matrix-items -- \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "identity install --items app,managed-identity --yes" \
    "intake install --items intake,$V --yes" \
    "intake install --items $F,data-connector,api-connector --yes" \
    "content install --items parser,$R,$H --yes" \
    "content install --items $W --yes" \
    "content install --items $HUB --yes" \
    "content install --items content --yes" \
    "playbooks install --items keyvault,playbook-connector,playbook-enrich,playbook-verdict,playbook-tune,automation-grant,automation-rules --yes" \
    "intake update --yes" "content update --yes" "playbooks update --yes" \
    "KEY:abstract install --items abstract-key,destination --yes" \
    "discovery inventory --yes" "discovery assessment --yes" "discovery compare --yes" "discovery export --yes" \
    "discovery install --items inventory-workbook --yes" \
    "versions" "diagnose"
  ;;
m-flags)
  # Option matrix, batch 4: the flags no other batch reaches, the old menus' --action forms, --input-file and --start.
  # Settings-only flags are set with `settings new` into a SEPARATE settings file, then read back with `settings show`.
  # Everything else is a read, a what-if or a re-run over what exists; nothing is removed.
  F2="$RUNS-flags"; mkdir -p "$F2"; BASE="$REPO/templates/azure"
  printf '{"parserReadsAsim": {"value": true}}\n' > "$F2/parser.parameters.json"
  printf 'Q\n' > "$F2/answers.txt"
  step "$(n 0)" matrix-flags -- \
    "setup install --yes" "diagnose --defender" "KEY:abstract fields" "list" "--help" "list --list pieces" \
    "--action prereqs --what-if-only" "--action check --log-file $F2/legacy-check.log" \
    "--action piece --piece parser --what-if-only --template-base $BASE" \
    "deploy --items parser --what-if --piece parser --parameters-file $F2/parser.parameters.json" \
    "deploy --items parser --what-if --piece parser --piece-parameters parser.parserReadsAsim=true" \
    "intake install --items intake --what-if --incremental" "intake install --items intake --what-if --fallback-table always" \
    "intake install --items intake --what-if --base $BASE" \
    "--legacy-menu discovery --action prereqs" \
    "--legacy-menu discovery --action inventory --run-in local --workspace-group $RG --subscription-reader no --output-folder $F2/discovery --days 7" \
    "--start discovery --input-file $F2/answers.txt" "--input-file $F2/answers.txt" "--width 120 versions"
  SET="$F2/settings.json"
  SUB="$(az account show --query id -o tsv)"
  step "$(n 0)" matrix-flags -- \
    "settings new --subscription $SUB --resource-group $RG --workspace $WS --location eastus --create-workspace --choice everything --vendors okta --families endpoint,cloud --asim all --lake-table AbstractLake_CL --lake-categories audit --content-hub --content parser --playbooks playbook-enrich --vendor-account $VA --destination-name abs-r6-flags-only --inactive --app-name abs-r6-cli-acme-app --client-id 4e61a4ed-9d9e-4473-a1c8-5071ddb9bac5 --principal-id 0d25c94e-8cd1-49b7-8f6f-b31ed9442e0d --key-vault $KV --days 7 --key-days 1 --store-once --output-folder $F2/discovery --subscription-reader no --workspace-group $RG --yes" \
    "settings show"
  ;;
q1-abstract)
  # QA1 row 1 (the coordinator's plan, 2026-12-05): one new key with the shortest expiry, stored only in the scratch vault,
  # and one inactive destination made with it. The tenant key is used once, to mint the new one, and is not stored.
  step "$(n 0)" qa1-abstract -- \
    "KEY:abstract install --items abstract-key-new --key-days 1 --yes" \
    "abstract install --items destination --yes" \
    "abstract status"
  ;;
q1-dest)
  # The destination step of q1-abstract again: Key Vault refused this account a read of the new key (403; the tool never
  # grants itself Key Vault Secrets User), so the tenant key is given for this one run, as the tool's own error offers.
  step "$(n 0)" qa1-abstract -- "KEY:abstract install --items destination --yes" "abstract status"
  ;;
q1-remove)
  # QA1 row 1: every remove command and flag of the option matrix, run by the tool over what q1-abstract and build made.
  # The order keeps each command meaningful: the Abstract objects first, then content, intake, then identity and group.
  step "$(n 0)" qa1-remove -- \
    "KEY:abstract remove --items destination --yes" \
    "KEY:abstract remove --items abstract-key-new --yes" \
    "abstract status" \
    "content remove --items parser,rule-finding --yes" \
    "uninstall --tables --yes" \
    "--action remove --remove rules --yes" \
    "intake remove --items intake --yes" \
    "discovery remove --yes" \
    "playbooks remove --items automation-rules --yes" \
    "remove --items keyvault --yes" \
    "identity remove --items app --yes" \
    "workspace remove --items resource-group --yes"
  ;;
a2-build)
  # ACME second group (rows 3 and 4 of the coordinator's plan, 2026-12-05). The ACME key goes into the scratch Key Vault
  # only (abstract-key); no API poller is connected. Content goes in as the content stack so uninstall has one to delete.
  step "$(n 0)" acme2-build -- \
    "settings new --resource-group $RG --workspace $WS --location eastus --key-vault $KV --vendors okta --families csl --vendor-account $VA --destination-name abs-r6-cli-acme2-unused --app-name abs-r6-$ENGINE-$TENANT-app --inactive --grant-automation-role --yes"
  python3 - "$SET" "$BASEURL" <<'PY'
import json, sys
p, url = sys.argv[1], sys.argv[2]
d = json.load(open(p)); d["abstract"]["baseUrl"] = url; json.dump(d, open(p, "w"), indent=2)
PY
  step "$(n 0)" acme2-build -- \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "playbooks install --items keyvault --yes" \
    "identity install --items app --yes" \
    "KEY:abstract install --items abstract-key --yes" \
    "intake install --items intake,vendor-okta,family-csl --yes" \
    "content install --items content --yes" \
    "deploy --items parser,rule-finding --yes" \
    "setup update --yes" "identity update --items app --yes" "workspace update --items sentinel --yes" \
    "KEY:abstract update --items abstract-key --yes" "discovery update --items inventory-workbook --yes" \
    "list asim" "list lake" "status --items intake,content,parser,rule-finding"
  ;;
a2-intake)
  # The intake step of a2-build again: the first run hung for 15 minutes in the vendor-okta what-if with no az process left
  # (stack sample in runs/r6-cli-acme2/hang-intake-sample.txt) and was stopped (exit 137).
  step "$(n 0)" acme2-intake -- "intake install --items intake,vendor-okta,family-csl --yes" "status --items intake,vendor-okta,family-csl"
  ;;
a2-piece)
  # Row 3, the template item: the abstract-destination piece reads the ACME key from the scratch vault inside its
  # deploymentScript (apiKeyVaultName). Inactive, its own name under the prefix, removed after (not on the keep list).
  step "$(n 0)" acme2-destination-piece -- \
    "abstract install --items abstract-destination --param abstract-destination.destinationName=abs-r6-armdest-piece --param abstract-destination.abstractDestinationActive=false --yes" \
    "abstract status --items abstract-destination"
  ;;
a2-piece-remove)
  step "$(n 0)" acme2-destination-piece-remove -- "abstract remove --items abstract-destination --yes" "abstract status --items abstract-destination"
  ;;
a2-row4)
  # Row 4: the Finding rule, the playbooks and the automation rules over the full template's main rule (asim-alert route).
  step "$(n 0)" acme2-row4-install -- \
    "deploy --items rule-finding --yes" \
    "playbooks install --items playbook-connector,playbook-enrich,playbook-verdict,playbook-tune --yes" \
    "playbooks install --items automation-grant --yes" \
    "playbooks install --items automation-rules --yes" \
    "playbooks status"
  ;;
a2-finding)
  # Row 4: rule-finding again (Sentinel refused its id for a while after content remove deleted it), through the bounded az
  # call; a what-if first as a read-only check of the same path.
  step "$(n 0)" acme2-finding-retry -- "deploy --items rule-finding --what-if" "deploy --items rule-finding --yes"
  ;;
a2-finding-once)
  step "$(n 0)" acme2-finding-once -- "deploy --items rule-finding --yes"
  ;;
a2-piece2)
  # Ship-blocker proof: a throwaway inactive piece destination, then the tool's own remove must delete its Abstract configuration.
  step "$(n 0)" acme2-piece-remove-proof -- \
    "abstract install --items abstract-destination --param abstract-destination.destinationName=abs-r6-armdest-piece2 --param abstract-destination.abstractDestinationActive=false --yes" \
    "KEY:abstract remove --items abstract-destination --yes"
  ;;
a3-intake)
  # Ship-blocker proof in its own small group (no Abstract object, nothing the kept destinations use): intake remove while
  # a vendor rule still uses the endpoint (kept, named), then with the endpoint free (deleted); then the group goes.
  step "$(n 0)" acme3-intake-remove -- \
    "settings new --resource-group $RG --workspace $WS --location eastus --vendors okta --vendor-account $VA --yes" \
    "workspace install --items resource-group,workspace,sentinel --yes" \
    "intake install --items intake,vendor-okta --yes" \
    "intake remove --items intake --yes" \
    "intake remove --items vendor-okta --yes" \
    "intake remove --items intake --yes" \
    "status --items intake,vendor-okta" \
    "workspace remove --items resource-group --yes"
  ;;
a2-matrix)
  # The rows Round 7's options list added that had no evidence: read-only commands and what-ifs only, on acme2.
  step "$(n 0)" acme2-matrix-rest -- \
    "report" \
    "status --items abstract" "status --items all" "status --items content-hub" "status --items discovery" \
    "status --items families" "status --items hub" "status --items hunting" "status --items hunting-queries" \
    "status --items identity" "status --items playbooks" "status --items rules" "status --items vendors" \
    "intake install --items solution --what-if --choice dataplane" \
    "intake install --items solution --what-if --choice content" \
    "intake install --items solution --what-if --choice dataplane-content" \
    "intake install --items intake --what-if --lake-table AbstractLake_CL --lake-categories network,web,file,process,authentication,configuration,iam,session"
  ;;
a2-restore)
  # Put back what a2-cleanup removed (Matt did not want the setup removed): the tool's own installs, as in row 4.
  step "$(n 0)" acme2-restore -- \
    "playbooks install --items playbook-connector,playbook-enrich,playbook-verdict,playbook-tune --yes" \
    "playbooks install --items automation-grant --yes" \
    "playbooks install --items automation-rules --yes" \
    "KEY:abstract status --items abstract-key" \
    "playbooks status"
  ;;
a2-enrich)
  step "$(n 0)" acme2-enrich-proof -- "KEY:playbooks test --playbook Abstract-Enrich-Incident --yes"
  ;;
a2-repro)
  # The delete paths of round 6's defects, on live state: each must list what it removed in its run record.
  step "$(n 0)" acme2-remove-paths -- \
    "content remove --items parser,rule-finding --yes" \
    "uninstall --tables --yes" \
    "intake remove --items intake --yes" \
    "--action remove --remove rules --yes" \
    "status --items intake,content,vendor-okta,family-csl"
  ;;
a2-cleanup)
  # DO NOT RUN: Matt does not want this setup removed (2026-12-06); what it removed was restored by a2-restore.
  echo 'a2-cleanup is retired: the acme2 setup is kept'; exit 2
  # Kept to validate and show (Matt, 2026-12-06): the ARM destinations abs-r6-armdest-active, abs-r6-armdest-active-csl and
  # abs-r6-armdest-inactive, with the group, the workspace, the DCRs and the app (and its client secret) they point at. So
  # no identity remove, no workspace remove and no intake remove here. Removed with the tool's own commands: the playbooks
  # and automation rules of row 4, and the ACME API key in the scratch vault (the kept destinations do not read it again).
  step "$(n 0)" acme2-cleanup -- \
    "playbooks remove --items automation-rules,automation-grant --yes" \
    "playbooks remove --items playbook-tune,playbook-verdict,playbook-enrich,playbook-connector --yes" \
    "KEY:abstract remove --items abstract-key --yes" \
    "status --items intake,app,keyvault,abstract-key,playbook-verdict,automation-rules"
  ;;
remove)
  step "$(n 5)" remove -- \
    "KEY:abstract remove --items destination --yes" \
    "KEY:abstract status" \
    "playbooks remove --items automation-rules,automation-grant --yes" \
    "playbooks remove --items playbook-tune,playbook-verdict,playbook-enrich,playbook-connector --yes" \
    "identity remove --items app --yes" \
    "workspace remove --items resource-group --yes"
  ;;
esac
