#!/usr/bin/env bash
# Abstract Security for Microsoft Sentinel: guided menu installer (Bash and the Azure CLI).
#
# Runs in Azure Cloud Shell (Bash) or anywhere the Azure CLI is signed in. Every choice is explained, has a default and
# is checked; nothing in Azure changes until you confirm. Each run writes a log file (no secret is ever written to it).
#
#   bash abstract-sentinel-menu.sh                       the menu
#   bash abstract-sentinel-menu.sh --help                every option
#   bash abstract-sentinel-menu.sh --non-interactive --yes --action deploy --resource-group RG --create-workspace \
#        --location eastus --vendors okta,csl-cef --store-once            a scripted full deployment
#
# @@GENERATED@@
set -uo pipefail

# ---------------------------------------------------------------------------------------------------------------------
# Data (generated from the same files as the portal form: build_forms.py, pieces/catalog.json, azuredeploy.json)
# ---------------------------------------------------------------------------------------------------------------------
# @@DATA@@

# ---------------------------------------------------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------------------------------------------------
INTERACTIVE=1; YES=0; ACTION=""; SUB=""; RG=""; LOC=""; WS=""; CREATE_WS=""; CHOICE=""; VENDORS_IN=""; FAMILIES_IN=""
STORE_ONCE=""; ASIM_IN=""; LAKE_TABLE=""; LAKE_CATS_IN=""; PRINCIPAL=""; HUB=""; PIECE=""; PIECE_PARAMS=(); BASE=""
LOG=""; WHATIF_ONLY=0; APP_NAME=""; CLIENT_ID=""; REMOVE_WHAT=""; OUT_DIR="."; CONTENT_IN=""; PLAYBOOKS_IN=""
VENDOR_ACCOUNT=""

usage() {
  cat <<'EOF'
Abstract Security for Microsoft Sentinel: guided menu installer

  bash abstract-sentinel-menu.sh [options]

With no options it opens the menu. Every option can be given on the command line so a run can be scripted.

  --action NAME             run one action and exit: prereqs, workspace, deploy, piece, settings, check, update,
                            remove, discovery
  --non-interactive         never ask; use the options and the defaults. Writes need --yes as well
  --yes                     answer yes to the confirmation before a change in Azure
  --what-if-only            preview the deployment (what-if) and stop
  --subscription ID|NAME    the Azure subscription (default: the one az is signed in to)
  --resource-group NAME     the resource group of the Microsoft Sentinel workspace
  --location REGION         region for a new resource group or workspace, for example eastus
  --workspace NAME          the Log Analytics workspace (existing, or the name of a new one)
  --create-workspace        create a new workspace with Microsoft Sentinel (default: use an existing one)
  --choice NAME             what a full deployment sets up: dataplane, content, dataplane-content (default), everything
  --vendors a,b             vendor tables to fill (see --list vendors); family-only vendors bring their family rule
  --families a,b            families that get their own Data Collection Rule: csl, syslog, windows, cloud, endpoint, saas
  --store-once              store each event once (keep events a vendor or ASim table stores out of AbstractEventLogs_CL)
  --asim all|a,b            also write Microsoft's ASim tables: all schemas, or the ones listed (see --list asim)
  --lake-table NAME         an Auxiliary-plan lake table, for example AbstractLake_CL
  --lake-categories a,b     event categories sent to the lake table (see --list lake)
  --content a,b             content to install (default all): connector, parsers, analytics-rules, hunting-queries,
                            workbooks, automation-rules
  --playbooks yes|no        install the three playbooks (default yes)
  --vendor-account ID       Abstract vendor account ID for the playbooks
  --principal-id GUID       Object ID of the Abstract app's service principal (Monitoring Metrics Publisher on each rule)
  --content-hub             also install the Microsoft Content hub solutions for the chosen vendors
  --piece ID                with --action piece: the piece to deploy (see --list pieces)
  --param NAME=VALUE        with --action piece: a template parameter (repeatable)
  --app-name NAME           with --action settings: the Entra app Abstract signs in as
  --client-id GUID          with --action settings: its Application (client) ID instead
  --out DIR                 where settings files go (default: the current folder)
  --remove what[,what]      with --action remove: content, rules, endpoint, workspace, resource-group
  --template-base DIR|URL   where the templates are (default: beside this script, else the public repository)
  --log FILE                the log file (default: ./abstract-sentinel-menu-<UTC time>.log)
  --list vendors|families|asim|lake|pieces   print the choices and exit
  -h, --help                this text

Exit codes: 0 done, 1 a step failed, 2 bad options, 4 a prerequisite is missing, 5 stopped before a change.
Set NO_COLOR=1 for plain output.
EOF
}

die_usage() { echo "error: $*" >&2; echo "Run with --help for every option." >&2; exit 2; }
LIST=""
while [ $# -gt 0 ]; do
  case "$1" in
    --action) ACTION="${2:-}"; shift 2 ;;
    --non-interactive) INTERACTIVE=0; shift ;;
    --yes) YES=1; shift ;;
    --what-if-only) WHATIF_ONLY=1; shift ;;
    --subscription) SUB="${2:-}"; shift 2 ;;
    --resource-group) RG="${2:-}"; shift 2 ;;
    --location) LOC="${2:-}"; shift 2 ;;
    --workspace) WS="${2:-}"; shift 2 ;;
    --create-workspace) CREATE_WS="yes"; shift ;;
    --choice) CHOICE="${2:-}"; shift 2 ;;
    --vendors) VENDORS_IN="${2:-}"; shift 2 ;;
    --families) FAMILIES_IN="${2:-}"; shift 2 ;;
    --store-once) STORE_ONCE="yes"; shift ;;
    --asim) ASIM_IN="${2:-}"; shift 2 ;;
    --lake-table) LAKE_TABLE="${2:-}"; shift 2 ;;
    --lake-categories) LAKE_CATS_IN="${2:-}"; shift 2 ;;
    --content) CONTENT_IN="${2:-}"; shift 2 ;;
    --playbooks) PLAYBOOKS_IN="${2:-}"; shift 2 ;;
    --vendor-account) VENDOR_ACCOUNT="${2:-}"; shift 2 ;;
    --principal-id) PRINCIPAL="${2:-}"; shift 2 ;;
    --content-hub) HUB="yes"; shift ;;
    --piece) PIECE="${2:-}"; shift 2 ;;
    --param) PIECE_PARAMS+=("${2:-}"); shift 2 ;;
    --app-name) APP_NAME="${2:-}"; shift 2 ;;
    --client-id) CLIENT_ID="${2:-}"; shift 2 ;;
    --out) OUT_DIR="${2:-}"; shift 2 ;;
    --remove) REMOVE_WHAT="${2:-}"; shift 2 ;;
    --template-base) BASE="${2:-}"; shift 2 ;;
    --log) LOG="${2:-}"; shift 2 ;;
    --list) LIST="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) die_usage "unknown option $1" ;;
  esac
done

# ---------------------------------------------------------------------------------------------------------------------
# Output, colour and the log
# ---------------------------------------------------------------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != "dumb" ]; then
  PINK=$'\033[38;2;255;33;107m'; TEAL=$'\033[38;2;1;230;157m'; AMBER=$'\033[38;2;245;198;30m'; BOLD=$'\033[1m'; DIM=$'\033[2m'; OFF=$'\033[0m'
else
  PINK=""; TEAL=""; AMBER=""; BOLD=""; DIM=""; OFF=""
fi
if [ -n "$LIST" ]; then LOG=/dev/null; fi
[ -n "$LOG" ] || LOG="./abstract-sentinel-menu-$(date -u +%Y%m%dT%H%M%SZ).log"
: > "$LOG" 2>/dev/null || { LOG="${TMPDIR:-/tmp}/abstract-sentinel-menu-$$.log"; : > "$LOG"; }
[ "$LOG" = /dev/null ] || chmod 600 "$LOG" 2>/dev/null || true

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"; }
say() { printf '%s\n' "$*"; log "say: $*"; }
ok() { printf '%s\n' "  ${TEAL}OK${OFF}    $*"; log "ok: $*"; }
warn() { printf '%s\n' "  ${AMBER}CHECK${OFF} $*"; log "warn: $*"; }
fail() { printf '%s\n' "  ${PINK}ERROR${OFF} $*" >&2; log "error: $*"; }
explain() { printf '%s\n' "$*" | fold -s -w 100 | sed "s/^/  ${DIM}/;s/\$/${OFF}/"; }
heading() { printf '\n%s\n' "${PINK}${BOLD}$*${OFF}"; log "== $*"; }

banner() {
  printf '%s\n' "${PINK}${BOLD}    _    _         _                  _     ${OFF}"
  printf '%s\n' "${PINK}${BOLD}   / \\  | |__  ___| |_ _ __ __ _  ___| |_   ${OFF}"
  printf '%s\n' "${PINK}${BOLD}  / _ \\ | '_ \\/ __| __| '__/ _\` |/ __| __|  ${OFF}"
  printf '%s\n' "${PINK}${BOLD} / ___ \\| |_) \\__ \\ |_| | | (_| | (__| |_   ${OFF}"
  printf '%s\n' "${PINK}${BOLD}/_/   \\_\\_.__/|___/\\__|_|  \\__,_|\\___|\\__|  ${OFF}"
  printf '%s\n' "${BOLD}Abstract Security for Microsoft Sentinel${OFF}  ${DIM}guided installer ${ABS_VERSION}${OFF}"
  printf '%s\n' "${DIM}Log file: ${LOG}${OFF}"
}

# Commands go to the log as typed, with the value of any secure parameter never present (they travel in a private file).
run_az() { log "az $*"; az "$@" 2>>"$LOG"; }

# ---------------------------------------------------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------------------------------------------------
REPLY_VALUE=""
ask() {   # ask "Question" "default" "regex" "message"  -> REPLY_VALUE
  local q="$1" def="${2:-}" rx="${3:-}" msg="${4:-}" a
  if [ "$INTERACTIVE" -eq 0 ]; then REPLY_VALUE="$def"; return 0; fi
  while :; do
    if [ -n "$def" ]; then printf '%s [%s]: ' "$q" "$def"; else printf '%s: ' "$q"; fi
    IFS= read -r a || a=""
    [ -n "$a" ] || a="$def"
    if [ -z "$rx" ] || printf '%s' "$a" | grep -Eq "$rx"; then REPLY_VALUE="$a"; log "answer: $q = $a"; return 0; fi
    fail "${msg:-That value is not valid.} Try again."
  done
}
ask_secret() {   # never echoed, never logged
  local q="$1" a
  if [ "$INTERACTIVE" -eq 0 ]; then REPLY_VALUE="${ABSTRACT_SECRET_VALUE:-}"; return 0; fi
  printf '%s (typing is hidden): ' "$q"; IFS= read -rs a || a=""; printf '\n'
  REPLY_VALUE="$a"; log "answer: $q = (hidden)"
}
yes_no() {   # yes_no "Question" y|n -> 0 for yes
  local q="$1" def="${2:-n}" a
  if [ "$INTERACTIVE" -eq 0 ]; then [ "$def" = "y" ]; return; fi
  while :; do
    printf '%s [%s]: ' "$q" "$([ "$def" = y ] && echo "Y/n" || echo "y/N")"
    IFS= read -r a || a=""
    a="$(printf '%s' "${a:-$def}" | tr '[:upper:]' '[:lower:]')"
    case "$a" in y|yes) log "answer: $q = yes"; return 0 ;; n|no) log "answer: $q = no"; return 1 ;; esac
    fail "Answer y or n."
  done
}
confirm() {   # confirm "what will change" -> 0 to go ahead
  say ""; say "${BOLD}About to change Azure:${OFF} $1"
  if [ "$YES" -eq 1 ]; then log "confirmed by --yes"; return 0; fi
  if [ "$INTERACTIVE" -eq 0 ]; then fail "Stopped before the change: add --yes to allow it."; exit 5; fi
  yes_no "Go ahead" n
}
pick_one() {   # pick_one "Question" default_index item... (item = value|label) -> REPLY_VALUE (value)
  local q="$1" def="$2"; shift 2
  local i=1 it n=$#
  if [ "$INTERACTIVE" -eq 0 ]; then eval "it=\${$def}"; REPLY_VALUE="${it%%|*}"; return 0; fi
  for it in "$@"; do printf '  %2d. %s\n' "$i" "${it#*|}"; i=$((i + 1)); done
  ask "$q (1-$n)" "$def" "^[0-9]+$" "Type a number from the list."
  if [ "$REPLY_VALUE" -lt 1 ] || [ "$REPLY_VALUE" -gt "$n" ]; then fail "Type a number from 1 to $n."; pick_one "$q" "$def" "$@"; return; fi
  eval "it=\${$REPLY_VALUE}"; REPLY_VALUE="${it%%|*}"
}
pick_many() {   # pick_many "Question" "default csv" item... -> REPLY_VALUE (csv of values)
  local q="$1" def="$2"; shift 2
  local i=1 it vals="" a sel ok_all
  if [ "$INTERACTIVE" -eq 0 ]; then REPLY_VALUE="$def"; return 0; fi
  for it in "$@"; do printf '  %2d. %s\n' "$i" "${it#*|}"; vals="$vals ${it%%|*}"; i=$((i + 1)); done
  explain "Type numbers or names separated by commas, 'all', or 'none'."
  while :; do
    ask "$q" "${def:-none}"
    a="$REPLY_VALUE"; sel=""; ok_all=1
    case "$a" in none|"") REPLY_VALUE=""; return 0 ;; all) REPLY_VALUE="$(echo $vals | tr ' ' ',')"; return 0 ;; esac
    for x in $(echo "$a" | tr ',' ' '); do
      if printf '%s' "$x" | grep -Eq '^[0-9]+$' && [ "$x" -ge 1 ] && [ "$x" -lt "$i" ]; then eval "it=\${$x}"; x="${it%%|*}"; fi
      case " $vals " in *" $x "*) sel="${sel:+$sel,}$x" ;; *) fail "'$x' is not in the list."; ok_all=0 ;; esac
    done
    [ "$ok_all" -eq 1 ] && { REPLY_VALUE="$sel"; return 0; }
  done
}
in_csv() { case ",$2," in *",$1,"*) return 0 ;; esac; return 1; }

# ---------------------------------------------------------------------------------------------------------------------
# Templates: beside this script (a clone or the downloaded folder) or the public repository
# ---------------------------------------------------------------------------------------------------------------------
HERE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || echo .)"
if [ -z "$BASE" ]; then
  if [ -f "$HERE_DIR/../../azure-destination-sentinel-solution/azuredeploy.json" ]; then BASE="$(cd "$HERE_DIR/../.." && pwd)"; else BASE="$ABS_RAW"; fi
fi
is_url() { case "$1" in http://*|https://*) return 0 ;; esac; return 1; }
tpl_args() {   # tpl_args <path under templates/azure> -> TPL_ARGS
  if is_url "$BASE"; then TPL_ARGS=(--template-uri "${BASE%/}/$1"); else
    [ -f "$BASE/$1" ] || { fail "Template $BASE/$1 is missing. Download the whole folder, or leave out --template-base."; return 1; }
    TPL_ARGS=(--template-file "$BASE/$1"); fi
}
fetch() {   # fetch <path under templates/azure> <dest>
  if is_url "$BASE"; then curl -fsSL "${BASE%/}/$1" -o "$2" 2>>"$LOG"; else cp "$BASE/$1" "$2"; fi
}

# ---------------------------------------------------------------------------------------------------------------------
# Azure state
# ---------------------------------------------------------------------------------------------------------------------
TAG_KEY="abstract-created-by"; TAG_VALUE="abstract-sentinel-menu"
need_login() {
  command -v az >/dev/null 2>&1 || { fail "The Azure CLI (az) is not installed. Open Azure Cloud Shell (Bash), which has it."; exit 4; }
  if ! az account show -o none 2>>"$LOG"; then fail "The Azure CLI is not signed in. Run: az login   (Cloud Shell is signed in already.)"; exit 4; fi
  if [ -n "$SUB" ]; then
    run_az account set --subscription "$SUB" || { fail "Subscription '$SUB' is not one you can use. List yours: az account list -o table"; exit 4; }
  fi
  SUB_ID="$(az account show --query id -o tsv)"; SUB_NAME="$(az account show --query name -o tsv)"
}
choose_subscription() {
  heading "Subscription"
  explain "The Azure subscription that holds (or will hold) the Microsoft Sentinel workspace."
  local n; n="$(az account list --query "length([?state=='Enabled'])" -o tsv 2>>"$LOG")"
  if [ "$INTERACTIVE" -eq 1 ] && [ -z "$SUB" ] && [ "${n:-1}" -gt 1 ]; then
    local items=() line
    while IFS=$'\t' read -r id name; do items+=("$id|$name ($id)"); done < <(az account list --query "[?state=='Enabled'].[id,name]" -o tsv)
    local def=1 i=1
    for line in "${items[@]}"; do [ "${line%%|*}" = "$SUB_ID" ] && def=$i; i=$((i + 1)); done
    pick_one "Subscription" "$def" "${items[@]}"
    run_az account set --subscription "$REPLY_VALUE" || { fail "Could not switch to that subscription."; return 1; }
    SUB_ID="$(az account show --query id -o tsv)"; SUB_NAME="$(az account show --query name -o tsv)"
  fi
  ok "Subscription $SUB_NAME ($SUB_ID)"
}
choose_resource_group() {   # choose_resource_group [existing]: with existing, a missing group is an error, never created
  local only_existing="${1:-}"
  heading "Resource group"
  explain "The resource group of the Microsoft Sentinel workspace. Everything this installer creates goes in it."
  if [ -z "$RG" ]; then ask "Resource group name" "abstract-sentinel" "^[-A-Za-z0-9._()]{1,90}$" "Use up to 90 letters, digits, - _ . ( )"; RG="$REPLY_VALUE"; fi
  if [ "$(az group exists -n "$RG" 2>>"$LOG")" = "true" ]; then
    LOC="${LOC:-$(az group show -n "$RG" --query location -o tsv)}"; ok "Resource group $RG ($LOC)"; return 0
  fi
  if [ -n "$only_existing" ]; then fail "Resource group $RG does not exist in this subscription. Check its name: az group list -o table"; return 2; fi
  warn "Resource group $RG does not exist yet."
  if [ -z "$LOC" ]; then ask "Region for it" "eastus" "^[a-z0-9]+$" "Use a region name such as eastus or westeurope."; LOC="$REPLY_VALUE"; fi
  az account list-locations --query "[?name=='$LOC'].name" -o tsv | grep -qx "$LOC" || { fail "'$LOC' is not an Azure region. List them: az account list-locations -o table"; return 1; }
  confirm "create the resource group $RG in $LOC" || return 5
  run_az group create -n "$RG" -l "$LOC" --tags "$TAG_KEY=$TAG_VALUE" -o none || { fail "Could not create $RG. Check you may create resource groups in this subscription."; return 1; }
  ok "Created resource group $RG"
}
WS_EXISTS=0; WS_REGION=""; WS_ID=""
read_workspace() {
  WS_EXISTS=0; WS_REGION=""; WS_ID=""
  [ -n "$WS" ] || return 0
  WS_ID="$(az resource show -g "$RG" -n "$WS" --resource-type Microsoft.OperationalInsights/workspaces --query id -o tsv 2>/dev/null || true)"
  if [ -n "$WS_ID" ]; then WS_EXISTS=1; WS_REGION="$(az resource show --ids "$WS_ID" --query location -o tsv)"; fi
}
sentinel_on() {
  az rest --method get --url "https://management.azure.com${WS_ID}/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01" -o none 2>/dev/null
}
choose_workspace() {
  choose_resource_group existing || return $?
  heading "Workspace"
  explain "$(text TT_workspaceMode)"
  local items=() line
  while IFS=$'\t' read -r name loc; do [ -n "$name" ] && items+=("$name|$name ($loc)"); done < <(az resource list -g "$RG" --resource-type Microsoft.OperationalInsights/workspaces --query "[].[name,location]" -o tsv 2>>"$LOG")
  if [ -z "$WS" ] && [ "$INTERACTIVE" -eq 1 ]; then
    items+=("__new__|Create a new workspace with Microsoft Sentinel")
    pick_one "Workspace" 1 "${items[@]}"
    if [ "$REPLY_VALUE" = "__new__" ]; then CREATE_WS="yes"; ask "Name of the new workspace" "abstract-sentinel-ws" "^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$" "Use 4 to 63 letters, digits or hyphens."; WS="$REPLY_VALUE"
    else CREATE_WS="no"; WS="$REPLY_VALUE"; fi
  fi
  [ -n "$WS" ] || { [ "$CREATE_WS" = "yes" ] && WS="abstract-sentinel-ws"; }
  [ -n "$WS" ] || { fail "No workspace: give --workspace NAME (and --create-workspace for a new one)."; return 2; }
  read_workspace
  if [ "$WS_EXISTS" -eq 1 ]; then
    CREATE_WS="no"
    if sentinel_on; then ok "Workspace $WS ($WS_REGION), Microsoft Sentinel is on"; else warn "Workspace $WS has no Microsoft Sentinel. The full deployment turns it on only for a workspace it creates: turn it on in Microsoft Sentinel, Create, pick $WS."; fi
  else
    [ "$CREATE_WS" = "yes" ] || { fail "Workspace $WS is not in $RG. Pick an existing one, or add --create-workspace."; return 2; }
    ok "A new workspace $WS will be created in $LOC by the full deployment, with Microsoft Sentinel on"
  fi
}

# ---------------------------------------------------------------------------------------------------------------------
# 1. Prerequisites
# ---------------------------------------------------------------------------------------------------------------------
check_prereqs() {
  heading "Prerequisites"
  need_login; ok "Signed in to Azure as $(az account show --query user.name -o tsv)"
  choose_subscription
  local v; v="$(az version --query '"azure-cli"' -o tsv 2>/dev/null)"; ok "Azure CLI $v"
  local missing=0 p state
  for p in "${PROVIDERS[@]}"; do
    state="$(az provider show -n "$p" --query registrationState -o tsv 2>/dev/null || echo NotRegistered)"
    if [ "$state" = "Registered" ]; then ok "Resource provider $p is registered"; else
      warn "Resource provider $p is $state. Register it: az provider register -n $p   (needs Contributor on the subscription)"; missing=1
      if [ "$INTERACTIVE" -eq 1 ] && yes_no "Register $p now" y; then run_az provider register -n "$p" -o none && ok "Registration of $p started (it can take a few minutes)"; fi
    fi
  done
  local oid roles scope
  oid="$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)"
  if [ -n "$RG" ]; then scope="/subscriptions/$SUB_ID/resourceGroups/$RG"; else scope="/subscriptions/$SUB_ID"; fi
  if [ -n "$oid" ]; then
    roles="$(az role assignment list --assignee "$oid" --include-inherited --include-groups --scope "$scope" --query "[].roleDefinitionName" -o tsv 2>/dev/null | sort -u | tr '\n' ',' )"
    case ",$roles" in
      *",Owner,"*) ok "You hold Owner on $scope: enough for every option" ;;
      *",Contributor,"*) case ",$roles" in *"User Access Administrator"*) ok "You hold Contributor and User Access Administrator on $scope" ;;
        *) warn "You hold Contributor on $scope. Enough without the role grants; the Abstract app's role on the rule and the playbook roles need Owner or User Access Administrator." ;; esac ;;
      *) warn "No Owner or Contributor role found for you on $scope (roles: ${roles:-none}). Ask for Owner, or Contributor plus User Access Administrator, on the resource group." ;;
    esac
  else
    warn "Could not read your roles (a guest or a service principal). You need Owner, or Contributor plus User Access Administrator, on the resource group."
  fi
  [ "$missing" -eq 0 ] && ok "Prerequisites checked" || warn "Some resource providers are not registered yet; deployments that use them fail until they are."
}

# ---------------------------------------------------------------------------------------------------------------------
# 3. Full deployment
# ---------------------------------------------------------------------------------------------------------------------
PREV_JSON=""
read_previous() {   # the last full deployment's parameters, as defaults for a rerun
  PREV_JSON="$(az deployment group show -g "$RG" -n "$DEPLOYMENT" --query properties.parameters -o json 2>/dev/null || true)"
}
prev() {   # prev <parameter> -> its value from the last deployment, as JSON, or empty
  [ -n "$PREV_JSON" ] || return 0
  printf '%s' "$PREV_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin) or {}; v=(d.get(sys.argv[1]) or {}).get("value"); print("" if v is None else (v if isinstance(v,str) else json.dumps(v)))' "$1" 2>/dev/null
}
prev_content() {   # prev_content <parameter> -> the value the last full deployment passed to its content (the tables the queries read)
  az deployment group show -g "$RG" -n abstract-sentinel-content --query "properties.parameters.$1.value" -o json 2>/dev/null | python3 -c 'import json,sys
try:
    v = json.load(sys.stdin)
except ValueError:
    v = None
print("" if v is None else json.dumps(v))' 2>/dev/null
}
json_list() { local csv="$1" out="" x; for x in $(echo "$csv" | tr ',' ' '); do out="${out:+$out,}\"$x\""; done; printf '[%s]' "$out"; }
csv_of() { printf '%s' "$1" | tr -d '[]" ' ; }

full_deploy() {
  local rerun="${1:-0}"
  need_login
  choose_resource_group || return $?
  choose_workspace || return $?
  [ "$rerun" -eq 1 ] && read_previous
  heading "What to set up"
  explain "$(text TT_choice)"
  local items=() line i=1 def=3
  for line in "${CHOICES[@]}"; do items+=("${line%%|*}|$(echo "$line" | cut -d'|' -f2)"); done
  if [ -z "$CHOICE" ]; then
    local dp ct; dp="$(prev deployDataPlane)"; ct="$(prev deployContent)"
    if [ -n "$dp$ct" ]; then case "$dp/$ct" in true/false) def=1 ;; false/true) def=2 ;; *) def=3 ;; esac; fi
    pick_one "What to set up" "$def" "${items[@]}"; CHOICE="$REPLY_VALUE"
  fi
  case "$CHOICE" in dataplane|content|dataplane-content|everything) ;; *) fail "--choice must be dataplane, content, dataplane-content or everything"; return 2 ;; esac
  local DP=true CT=true; [ "$CHOICE" = "dataplane" ] && CT=false; [ "$CHOICE" = "content" ] && DP=false
  local P=()   # name=json
  P+=("deployDataPlane=$DP" "deployContent=$CT" "tags={\"$TAG_KEY\":\"$TAG_VALUE\"}")
  if [ "$CREATE_WS" = "yes" ]; then P+=("createWorkspace=true" "workspaceName=\"$WS\"" "location=\"$LOC\"")
  else P+=("createWorkspace=false" "workspaceName=\"$WS\"" "location=\"$WS_REGION\"" "existingWorkspaceLocation=\"$WS_REGION\""); fi
  local vendors="" fams="" asim="" cats="" content=""
  if [ "$DP" = true ]; then
    heading "The Abstract app"
    explain "$(text TT_principalIdManual)"
    explain "Leave it empty to skip the grant now; add it later by running this again."
    if [ -z "$PRINCIPAL" ]; then ask "Object ID of the Abstract app's service principal" "$(prev principalId)" "^$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$" "Paste a GUID, or leave it empty."; PRINCIPAL="$REPLY_VALUE"; fi
    [ -n "$PRINCIPAL" ] && P+=("principalId=\"$PRINCIPAL\"")
    heading "Vendor tables"
    explain "$(text TT_nativeVendors)"
    items=(); for line in "${VENDORS[@]}"; do IFS='|' read -r o l f fo t n <<<"$line"; items+=("$o|$l  -> $t$([ "$fo" = yes ] && echo "  (own rule: family $f)")"); done
    if [ -n "$VENDORS_IN" ]; then vendors="$VENDORS_IN"; else pick_many "Vendors" "$(csv_of "$(prev nativeVendors)")" "${items[@]}"; vendors="$REPLY_VALUE"; fi
    for x in $(echo "$vendors" | tr ',' ' '); do vendor_row "$x" >/dev/null || { fail "Unknown vendor '$x'. See --list vendors."; return 2; }; done
    heading "Families with their own rule"
    explain "$(text TT_laneFamilies)"
    items=(); for line in "${FAMILIES[@]}"; do items+=("${line%%|*}|${line%%|*}: ${line#*|}"); done
    local need_f=""
    for x in $(echo "$vendors" | tr ',' ' '); do IFS='|' read -r o l f fo t n <<<"$(vendor_row "$x")"; [ "$fo" = yes ] && ! in_csv "$f" "$need_f" && need_f="${need_f:+$need_f,}$f"; done
    if [ -n "$FAMILIES_IN" ]; then fams="$FAMILIES_IN"; else pick_many "Families" "$(csv_of "$(prev laneFamilies)")" "${items[@]}"; fams="$REPLY_VALUE"; fi
    for x in $(echo "$need_f" | tr ',' ' '); do in_csv "$x" "$fams" || { fams="${fams:+$fams,}$x"; ok "Added family $x: a vendor you chose runs only on its family rule"; }; done
    for x in $(echo "$fams" | tr ',' ' '); do family_known "$x" || { fail "Unknown family '$x'. See --list families."; return 2; }; done
    heading "Store each event once"
    explain "$(text TT_excludeAsimFromAbstractTable)"
    if [ -z "$STORE_ONCE" ]; then if yes_no "Store each event once" "$([ "$(prev excludeAsimFromAbstractTable)" = true ] && echo y || echo n)"; then STORE_ONCE=yes; else STORE_ONCE=no; fi; fi
    heading "Microsoft's ASIM tables"
    explain "With ASIM on, each event that maps to a schema is also written to that schema's ASim table, where Microsoft's normalised content reads it."
    items=(); for line in "${ASIM_SCHEMAS[@]}"; do items+=("${line%%|*}|${line%%|*}: ${line#*|}"); done
    if [ -n "$ASIM_IN" ]; then asim="$ASIM_IN"; elif yes_no "Write the ASIM tables" "$([ "$(prev enableAsim)" = true ] && echo y || echo n)"; then pick_many "ASIM schemas" "all" "${items[@]}"; asim="${REPLY_VALUE:-none}"; else asim="none"; fi
    heading "Data lake"
    explain "Chosen event categories go to an Auxiliary-plan table instead: lower cost, kept longer, searched less."
    if [ -z "$LAKE_TABLE" ] && [ "$INTERACTIVE" -eq 1 ] && yes_no "Send some categories to a lake table" n; then
      ask "Lake table name (ends in _CL)" "AbstractLake_CL" "^[A-Za-z][A-Za-z0-9_]{0,40}_CL$" "Use letters, digits and _, ending in _CL."; LAKE_TABLE="$REPLY_VALUE"
    fi
    if [ -n "$LAKE_TABLE" ]; then
      items=(); for line in "${LAKE_CATS[@]}"; do items+=("${line%%|*}|${line%%|*}: ${line#*|}"); done
      if [ -n "$LAKE_CATS_IN" ]; then cats="$LAKE_CATS_IN"; else pick_many "Categories for the lake" "network" "${items[@]}"; cats="$REPLY_VALUE"; fi
      [ -n "$cats" ] || { fail "A lake table needs at least one category."; return 2; }
    fi
    heading "Microsoft Content hub solutions"
    explain "$(text TT_installContentHubSolutions)"
    if [ -z "$HUB" ]; then if [ -n "$vendors" ] && yes_no "Install the Content hub solutions for the vendors you chose" n; then HUB=yes; else HUB=no; fi; fi
    P+=("nativeVendors=$(json_list "$vendors")" "laneFamilies=$(json_list "$fams")")
    [ "$STORE_ONCE" = yes ] && P+=("excludeAsimFromAbstractTable=true") || P+=("excludeAsimFromAbstractTable=false")
    case "$asim" in none|"") P+=("enableAsim=false") ;; all) P+=("enableAsim=true" "asimSchemas=[\"*\"]") ;; *) P+=("enableAsim=true" "asimSchemas=$(json_list "$asim")") ;; esac
    [ -n "$LAKE_TABLE" ] && P+=("lakeTableName=\"$LAKE_TABLE\"" "lakeCategories=$(json_list "$cats")")
    [ "$HUB" = yes ] && P+=("installContentHubSolutions=true")
  fi
  if [ "$CT" = true ]; then
    heading "Content"
    explain "The Abstract content: the data connector page, the ASim_AbstractEvent parser, six analytics rules (installed off), four hunting queries, the workbook and an automation rule."
    items=("connector|Data connector page" "parsers|Parser ASim_AbstractEvent" "analytics-rules|Analytics rules (installed off)" "hunting-queries|Hunting queries" "workbooks|Workbook" "automation-rules|Automation rule (installed off)")
    if [ -n "$CONTENT_IN" ]; then content="$CONTENT_IN"; else pick_many "Content to install" "all" "${items[@]}"; content="$REPLY_VALUE"; fi
    [ "$content" = "all" ] && content="connector,parsers,analytics-rules,hunting-queries,workbooks,automation-rules"
    for pair in "connector:deployDataConnectors" "parsers:deployParsers" "analytics-rules:deployAnalyticsRules" "hunting-queries:deployHuntingQueries" "workbooks:deployWorkbooks" "automation-rules:deployAutomationRules"; do
      in_csv "${pair%%:*}" "$content" && P+=("${pair#*:}=true") || P+=("${pair#*:}=false")
    done
    heading "Playbooks"
    explain "Three Logic Apps (Enrich incident, ASTRO Verdict, Tune at source) that call the Abstract API. They need the Abstract API key on their Abstract connection and your vendor account ID; both can be added later."
    if [ -z "$PLAYBOOKS_IN" ]; then if yes_no "Install the playbooks" y; then PLAYBOOKS_IN=yes; else PLAYBOOKS_IN=no; fi; fi
    if [ "$PLAYBOOKS_IN" = yes ]; then
      P+=("deployPlaybooks=true")
      if [ -z "$VENDOR_ACCOUNT" ]; then ask "Abstract vendor account ID (empty to set later)" "$(prev abstractVendorAccountId)" "^[A-Za-z0-9_-]{0,64}$" "Letters, digits, - and _ only."; VENDOR_ACCOUNT="$REPLY_VALUE"; fi
      [ -n "$VENDOR_ACCOUNT" ] && P+=("abstractVendorAccountId=\"$VENDOR_ACCOUNT\"")
    else P+=("deployPlaybooks=false"); fi
  fi
  heading "Summary"
  say "  Subscription   $SUB_NAME"
  say "  Resource group $RG"
  say "  Workspace      $WS ($([ "$CREATE_WS" = yes ] && echo "new, in $LOC" || echo existing))"
  say "  Sets up        $(choice_label "$CHOICE")"
  [ "$DP" = true ] && { say "  Vendors        ${vendors:-none}"; say "  Family rules   ${fams:-none}"; say "  Store once     ${STORE_ONCE:-no}"; say "  ASIM           ${asim:-none}"; say "  Lake           ${LAKE_TABLE:-none} ${cats:+($cats)}"; say "  Content hub    ${HUB:-no}"; }
  [ "$CT" = true ] && { say "  Content        ${content:-none}"; say "  Playbooks      ${PLAYBOOKS_IN:-no}"; }
  deploy_template "azure-destination-sentinel-solution/azuredeploy.json" "$DEPLOYMENT" "the full deployment into $RG" "${P[@]}"
}

# deploy_template <template path> <deployment name> <what> name=json...  (what-if, confirm, create, one retry on InvalidOutputTable)
deploy_template() {
  local path="$1" name="$2" what="$3"; shift 3
  tpl_args "$path" || return 1
  local pfile; pfile="$(mktemp "${TMPDIR:-/tmp}/abstract-params.XXXXXX")"; chmod 600 "$pfile"
  python3 - "$pfile" "$@" <<'PY' || { rm -f "$pfile"; fail "Could not write the parameters."; return 1; }
import json, sys
out = {}
for kv in sys.argv[2:]:
    k, v = kv.split("=", 1)
    try:
        out[k] = {"value": json.loads(v)}
    except ValueError:
        out[k] = {"value": v}
json.dump({"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", "contentVersion": "1.0.0.0", "parameters": out}, open(sys.argv[1], "w"), indent=1)
PY
  log "parameters for $name: $(python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["parameters"]; print(json.dumps({k:("(hidden)" if k in ("abstractApiKey","abstractClientSecret") else v["value"]) for k,v in d.items()}))' "$pfile")"
  heading "Preview (what-if)"
  explain "Azure lists what the deployment would create or change. Nothing changes yet."
  local wi
  wi="$(az deployment group what-if -g "$RG" -n "$name" "${TPL_ARGS[@]}" --parameters @"$pfile" --no-pretty-print --query "changes[].changeType" -o tsv 2>>"$LOG")"
  if [ $? -ne 0 ]; then rm -f "$pfile"; fail "Azure refused the preview. The reason is in $LOG (search for 'ERROR'). Fix the value it names and run again."; tail -5 "$LOG" | sed 's/^/    /' >&2; return 1; fi
  printf '%s\n' "$wi" | sort | uniq -c | while read -r c k; do say "  $k: $c"; done
  if [ "$WHATIF_ONLY" -eq 1 ]; then rm -f "$pfile"; ok "Preview only (--what-if-only): nothing changed"; return 0; fi
  if ! confirm "$what"; then rm -f "$pfile"; warn "Stopped. Nothing changed."; return 5; fi
  heading "Deploying"
  explain "This takes a few minutes for a piece and up to about 25 for a full deployment on a new workspace."
  local out rc
  out="$(az deployment group create -g "$RG" -n "$name" "${TPL_ARGS[@]}" --parameters @"$pfile" --query "{state:properties.provisioningState, outputs:properties.outputs}" -o json 2>&1)"; rc=$?
  if [ $rc -ne 0 ] && printf '%s' "$out" | grep -q InvalidOutputTable; then
    warn "Microsoft Sentinel has not created its tables yet on this new workspace. Waiting 3 minutes, then deploying again (a rerun changes nothing that already succeeded)."
    sleep 180
    out="$(az deployment group create -g "$RG" -n "$name" "${TPL_ARGS[@]}" --parameters @"$pfile" --query "{state:properties.provisioningState, outputs:properties.outputs}" -o json 2>&1)"; rc=$?
  fi
  rm -f "$pfile"
  printf '%s\n' "$out" >> "$LOG"
  if [ $rc -ne 0 ]; then fail "The deployment failed. Its error is in $LOG; in the portal: $RG, Deployments, $name. Fix what it names and choose Rerun or update."; return 1; fi
  ok "Deployment $name succeeded"
  printf '%s' "$out" | python3 -c '
import json, sys
o = (json.load(sys.stdin) or {}).get("outputs") or {}
for k in ("workspaceName", "dataCollectionEndpointUrl", "dataCollectionRuleImmutableId", "logStreamName", "dataCollectionRuleName", "workbookId"):
    if k in o and o[k].get("value") not in (None, ""):
        print("  %-30s %s" % (k, o[k]["value"]))
for f in (o.get("laneDataCollectionRules") or {}).get("value") or []:
    if f:
        print("  %-30s %s (%s)" % ("family rule " + f.get("family", ""), f.get("data_collection_rule_name", ""), f.get("data_collection_rule_id", "")))
' 2>/dev/null
}

# ---------------------------------------------------------------------------------------------------------------------
# 4. One piece
# ---------------------------------------------------------------------------------------------------------------------
deploy_piece() {
  need_login
  choose_resource_group || return $?
  local id="$PIECE" line
  if [ -z "$id" ]; then
    heading "Deploy one piece"
    explain "Each piece is a small template of its own, the same item the full deployment would install."
    local items=(); for line in "${GROUPS[@]}"; do items+=("$line"); done
    pick_one "Kind of piece" 1 "${items[@]}"; local g="$REPLY_VALUE"
    items=(); for line in "${PIECES[@]}"; do IFS='|' read -r pid pg pl _ _ _ <<<"$line"; [ "$pg" = "$g" ] && items+=("$pid|$pl"); done
    pick_one "Piece" 1 "${items[@]}"; id="$REPLY_VALUE"
  fi
  line="$(piece_row "$id")" || { fail "Unknown piece '$id'. See --list pieces."; return 2; }
  IFS="|" read -r pid pg pl pt pd _ <<<"$line"
  if [ "$pid" = "discovery" ]; then run_discovery; return; fi
  heading "$pl"
  explain "$(piece_text "$pid" what)"
  explain "Needs: $(piece_text "$pid" needs)"
  case "$pg" in vendor|family|rule|hunting|content|playbook|hub) [ -n "$WS" ] || choose_workspace || return $?; read_workspace
    [ "$WS_EXISTS" -eq 1 ] || { fail "Workspace $WS is not in $RG yet. Run the full deployment first (Azure resources), or pick an existing workspace."; return 2; } ;; esac
  local P=("tags={\"$TAG_KEY\":\"$TAG_VALUE\"}") kv name val desc def typ given
  # the template has no tags parameter for content pieces: drop it there
  piece_has_param "$pid" tags || P=()
  read_previous
  for name in $(piece_params "$pid"); do
    given=""; for kv in "${PIECE_PARAMS[@]+"${PIECE_PARAMS[@]}"}"; do [ "${kv%%=*}" = "$name" ] && given="${kv#*=}"; done
    IFS='|' read -r typ def desc <<<"$(piece_param "$pid" "$name")"
    case "$name" in
      workspace|workspaceName) val="\"$WS\"" ;;
      location|workspaceLocation) val="\"$WS_REGION\"" ;;
      parserNativeVendors|enabledNativeVendors|parserReadsAsim) val="$(prev_content "$name")" ;;   # what the full deployment gave its content
      principalId) val="\"${PRINCIPAL:-$(prev principalId)}\"" ;;
      abstractVendorAccountId) val="\"${VENDOR_ACCOUNT:-$(prev abstractVendorAccountId)}\"" ;;
      *) val="" ;;
    esac
    if [ -n "$given" ]; then case "$typ" in string|securestring) val="\"$given\"" ;; *) val="$given" ;; esac
    elif in_csv "$name" "$(piece_inputs "$pid")" && [ "$name" != workspace ] && [ "$name" != workspaceName ]; then
      explain "$desc"
      case "$typ" in
        bool) if yes_no "$name" "$([ "${def:-false}" = true ] && echo y || echo n)"; then val=true; else val=false; fi ;;
        securestring) ask_secret "$name"; [ -n "$REPLY_VALUE" ] && { val="\"$REPLY_VALUE\""; } ;;
        *) local d2; d2="$(printf '%s' "$val" | tr -d '"')"; ask "$name" "${d2:-$def}" '^[^"\\]*$' "Quotes and backslashes are not allowed."; val="\"$REPLY_VALUE\"" ;;
      esac
    fi
    [ -n "$val" ] && [ "$val" != '""' ] && P+=("$name=$val")
  done
  # a Data Collection Rule piece needs the endpoint and refuses a rule this installer did not make
  case "$pg" in vendor|family)
    local dce rn; dce="$(pval dataCollectionEndpointName abstract-dce "${P[@]}")"; rn="$(pval name "" "${P[@]}")"
    az resource show -g "$RG" -n "$dce" --resource-type Microsoft.Insights/dataCollectionEndpoints -o none 2>/dev/null || { fail "No Data Collection Endpoint $dce in $RG. Run the full deployment (Azure resources) first, or give the endpoint's name."; return 2; }
    local tagged; tagged="$(az resource show -g "$RG" -n "$rn" --resource-type Microsoft.Insights/dataCollectionRules --query "tags.\"abstract-lane-family\"" -o tsv 2>/dev/null || true)"
    if az resource show -g "$RG" -n "$rn" --resource-type Microsoft.Insights/dataCollectionRules -o none 2>/dev/null && [ -z "$tagged" ]; then
      fail "A rule named $rn exists and was not made by Abstract: deploying would replace its dataflows. Choose another name with --param name=..."; return 2; fi ;;
  esac
  deploy_template "$pt" "$pd" "deploy $pl into $RG" "${P[@]}"
}
pval() { local n="$1" d="$2" kv; shift 2; for kv in "$@"; do [ "${kv%%=*}" = "$n" ] && { printf '%s' "${kv#*=}" | tr -d '"'; return; }; done; printf '%s' "$d"; }

# ---------------------------------------------------------------------------------------------------------------------
# 5. The Abstract settings (get-abstract-settings.sh)
# ---------------------------------------------------------------------------------------------------------------------
print_settings() {
  need_login
  choose_resource_group existing || return $?
  heading "The Abstract settings"
  explain "Every value the Abstract Azure Sentinel Destination needs, one set per Data Collection Rule, with where each one is in the portal. It only reads Azure."
  local script; script="$(mktemp "${TMPDIR:-/tmp}/get-abstract-settings.XXXXXX")"
  if [ -f "$HERE_DIR/get-abstract-settings.sh" ]; then cp "$HERE_DIR/get-abstract-settings.sh" "$script"; else fetch "azure-destination-sentinel-solution/scripts/get-abstract-settings.sh" "$script" || { fail "Could not download get-abstract-settings.sh."; return 1; }; fi
  local rules=() r dce
  while IFS= read -r r; do [ -n "$r" ] && rules+=(--dcr "$r"); done < <(az resource list -g "$RG" --resource-type Microsoft.Insights/dataCollectionRules --query "[?tags.\"abstract-main-rule\" || starts_with(name, 'abstract-dcr')].name" -o tsv 2>>"$LOG")
  [ ${#rules[@]} -gt 0 ] || { fail "No Abstract Data Collection Rule in $RG. Run the full deployment first."; rm -f "$script"; return 1; }
  dce="$(az resource list -g "$RG" --resource-type Microsoft.Insights/dataCollectionEndpoints --query "[?starts_with(name,'abstract')].name | [0]" -o tsv)"
  if [ -z "$APP_NAME" ] && [ -z "$CLIENT_ID" ]; then
    CLIENT_ID="$(az deployment group show -g "$RG" -n "$DEPLOYMENT" --query "properties.outputs.abstractAppClientId.value" -o tsv 2>/dev/null || true)"
    if [ -z "$CLIENT_ID" ]; then
      explain "The Entra app Abstract signs in as: its display name, or its Application (client) ID."
      ask "App name or client ID" "Abstract-Sentinel-App" '^[^"\\]+$' "Type a name or a client ID."
      if printf '%s' "$REPLY_VALUE" | grep -Eq '^[0-9a-fA-F-]{36}$'; then CLIENT_ID="$REPLY_VALUE"; else APP_NAME="$REPLY_VALUE"; fi
    fi
  fi
  local who=(); [ -n "$CLIENT_ID" ] && who=(--client-id "$CLIENT_ID") || who=(--app-name "$APP_NAME")
  log "get-abstract-settings.sh --resource-group $RG --dce $dce ${rules[*]} ${who[*]} --out $OUT_DIR"
  bash "$script" --resource-group "$RG" --dce "$dce" "${rules[@]}" "${who[@]}" --out "$OUT_DIR" 2>&1 | tee -a "$LOG"
  local rc=${PIPESTATUS[0]}; rm -f "$script"
  [ "$rc" -eq 0 ] && ok "Enter each set in Abstract: Pipelines, Integrations, Available, Azure Sentinel Destination. The client secret is never printed." || fail "Could not read the settings; the reason is above."
  return "$rc"
}

# ---------------------------------------------------------------------------------------------------------------------
# 6. Check it worked
# ---------------------------------------------------------------------------------------------------------------------
la_query() {   # la_query <KQL> -> tsv rows
  local body; body="$(python3 -c 'import json,sys; print(json.dumps({"query": sys.argv[1]}))' "$1")"
  az rest --method post --url "https://management.azure.com${WS_ID}/api/query?api-version=2020-08-01" --body "$body" --query "Tables[0].Rows" -o tsv 2>>"$LOG"
}
check_worked() {
  need_login
  choose_resource_group existing || return $?
  [ -n "$WS" ] || choose_workspace || return $?
  read_workspace
  [ "$WS_EXISTS" -eq 1 ] || { fail "Workspace $WS is not in $RG."; return 2; }
  heading "Data Collection Rules"
  local tables="AbstractEventLogs_CL" name state streams s problems=0
  while IFS=$'\t' read -r name id; do
    [ -n "$name" ] || continue
    state="$(az rest --method get --url "https://management.azure.com${id}?api-version=2024-03-11" --query properties.provisioningState -o tsv 2>>"$LOG")"
    streams="$(az rest --method get --url "https://management.azure.com${id}?api-version=2024-03-11" --query "properties.dataFlows[].outputStream" -o tsv 2>>"$LOG" | sort -u | tr '\n' ' ')"
    [ "$state" = "Succeeded" ] && ok "Rule $name: $state, writes ${streams}" || { warn "Rule $name: $state. Open it in Monitor, Data Collection Rules, and redeploy."; problems=1; }
    for s in $streams; do s="${s#Custom-}"; s="${s#Microsoft-}"; case " $tables " in *" $s "*) ;; *) tables="$tables $s" ;; esac; done
  done < <(az resource list -g "$RG" --resource-type Microsoft.Insights/dataCollectionRules --query "[?tags.\"abstract-main-rule\" || starts_with(name,'abstract-dcr')].[name,id]" -o tsv 2>>"$LOG")
  heading "Tables receiving data (last 24 hours)"
  explain "A table with no rows is not proof that nothing was sent: new data takes a few minutes to show, and Abstract sends only the sources you routed to this destination."
  local t rows
  for t in $tables; do
    rows="$(la_query "$t | where TimeGenerated > ago(24h) | summarize Rows=count(), Last=max(TimeGenerated)" | head -1)"
    if [ -z "$rows" ]; then rows="$(la_query "$t | where TimeGenerated > ago(24h) | summarize Rows=count(), Last=max(TimeGenerated)" | head -1)"; fi   # one retry: an empty answer can be transient
    case "$rows" in ""|0*) warn "$t: no rows in 24 hours (or the table does not exist yet). Check Abstract routes a source to this destination." ;;
      *) ok "$t: $(printf '%s' "$rows" | cut -f1) rows, last $(printf '%s' "$rows" | cut -f2)" ;; esac
  done
  heading "Ingestion errors"
  rows="$(la_query "DCRLogErrors | where TimeGenerated > ago(24h) | summarize Errors=count() by InputStreamId, OperationName | take 10" 2>/dev/null)"
  if [ -z "$rows" ]; then ok "No rows in DCRLogErrors in 24 hours"; else warn "DCRLogErrors has rows (stream, operation, count):"; printf '%s\n' "$rows" | sed 's/^/      /'; problems=1; fi
  heading "Analytics rules"
  local listed=0
  while IFS=$'\t' read -r dn en; do
    [ -n "$dn" ] || continue; listed=1
    [ "$en" = "true" ] && ok "$dn: on" || warn "$dn: installed off. Turn it on in Microsoft Sentinel, Analytics, when you have reviewed it."
  done < <(az rest --method get --url "https://management.azure.com${WS_ID}/providers/Microsoft.SecurityInsights/alertRules?api-version=2024-03-01" --query "value[?starts_with(properties.displayName,'Abstract Security')].[properties.displayName,properties.enabled]" -o tsv 2>>"$LOG")
  [ "$listed" -eq 1 ] || warn "No Abstract analytics rule in $WS. Install the content (full deployment, or a rule piece)."
  [ "$problems" -eq 0 ] && ok "Checks done" || warn "Checks done; see the lines marked CHECK."
}

# ---------------------------------------------------------------------------------------------------------------------
# 8. Remove what this installer created
# ---------------------------------------------------------------------------------------------------------------------
remove_created() {
  need_login
  choose_resource_group existing || return $?
  heading "Remove"
  explain "Removes only what this installer made: the content it installs, Data Collection Rules tagged as Abstract's, the endpoint and resources it tagged, and the workspace or resource group only when this installer created them. It lists everything first."
  local what="$REMOVE_WHAT"
  if [ -z "$what" ]; then
    pick_many "What to remove" "content,rules" "content|The Abstract content in the workspace (rules, hunting queries, parser, workbook, connector page, playbooks)" \
      "rules|Abstract Data Collection Rules (the main rule, family rules and vendor rules)" "endpoint|Resources this installer tagged (endpoint, playbook connections, identities)" \
      "workspace|The workspace, only if this installer created it" "resource-group|The whole resource group, only if this installer created it"
    what="$REPLY_VALUE"
  fi
  [ -n "$what" ] || { warn "Nothing chosen. Nothing removed."; return 0; }
  local ids=() id line rg_tag
  [ -n "$WS" ] || WS="$(az resource list -g "$RG" --resource-type Microsoft.OperationalInsights/workspaces --query "[0].name" -o tsv 2>/dev/null)"
  read_workspace
  local urls=()   # workspace content: deleted through the REST API, each with its own API version
  if in_csv content "$what" && [ "$WS_EXISTS" -eq 1 ]; then
    # the content is found by its names, never by id: each kind is listed and filtered to the Abstract items, the items
    # first and their metadata, templates and package last (Azure lists saved searches in lower case)
    local kind api filt n2 si="providers/Microsoft.SecurityInsights" pkg="Abstract Security for Microsoft Sentinel"
    for line in "$si/alertRules|2023-02-01-preview|value[?starts_with(properties.displayName,'Abstract Security')].name" \
                "$si/automationRules|2023-02-01-preview|value[?starts_with(properties.displayName,'Abstract Security')].name" \
                "$si/dataConnectorDefinitions|2022-09-01-preview|value[?name=='AbstractSecurityConnector'].name" \
                "savedSearches|2022-10-01|value[?name=='ASim_AbstractEvent' || starts_with(name,'Abstract_') || name=='asim_abstractevent' || starts_with(name,'abstract_')].name" \
                "$si/metadata|2023-04-01-preview|value[?properties.source.name=='$pkg'].name" \
                "$si/contentTemplates|2023-04-01-preview|value[?properties.source.name=='$pkg'].name" \
                "$si/contentPackages|2024-09-01|value[?properties.displayName=='$pkg'].name"; do
      IFS='|' read -r kind api filt <<<"$line"
      while IFS= read -r n2; do [ -n "$n2" ] && urls+=("https://management.azure.com${WS_ID}/${kind}/${n2##*/}?api-version=${api}"); done < <(
        az rest --method get --url "https://management.azure.com${WS_ID}/${kind}?api-version=${api}" --query "$filt" -o tsv 2>>"$LOG")
    done
    while IFS= read -r id; do [ -n "$id" ] && ids+=("$id"); done < <(
      az resource list -g "$RG" --resource-type Microsoft.Logic/workflows --query "[?starts_with(name,'Abstract-')].id" -o tsv 2>/dev/null
      az resource list -g "$RG" --resource-type Microsoft.Web/connections --query "[?starts_with(name,'abstractsecurity-') || starts_with(name,'azuresentinel-Abstract-')].id" -o tsv 2>/dev/null
      az resource list -g "$RG" --resource-type Microsoft.Web/customApis --query "[?name=='Abstract-Security-API'].id" -o tsv 2>/dev/null
      az rest --method get --url "https://management.azure.com/subscriptions/$SUB_ID/resourceGroups/$RG/providers/Microsoft.Insights/workbooks?api-version=2023-06-01&category=sentinel" --query "value[?properties.displayName=='Abstract Security for Microsoft Sentinel'].id" -o tsv 2>/dev/null)
  fi
  if in_csv rules "$what"; then
    while IFS= read -r id; do [ -n "$id" ] && ids+=("$id"); done < <(az resource list -g "$RG" --resource-type Microsoft.Insights/dataCollectionRules --query "[?tags.\"abstract-main-rule\" || tags.\"$TAG_KEY\"=='$TAG_VALUE'].id" -o tsv 2>/dev/null)
  fi
  if in_csv endpoint "$what"; then
    while IFS= read -r id; do [ -n "$id" ] && ids+=("$id"); done < <(az resource list -g "$RG" --tag "$TAG_KEY=$TAG_VALUE" --query "[?type!='Microsoft.OperationalInsights/workspaces' && type!='Microsoft.Insights/dataCollectionRules'].id" -o tsv 2>/dev/null)
  fi
  if in_csv workspace "$what" && [ "$WS_EXISTS" -eq 1 ]; then
    if [ "$(az resource show --ids "$WS_ID" --query "tags.\"$TAG_KEY\"" -o tsv 2>/dev/null)" = "$TAG_VALUE" ]; then ids+=("$WS_ID"); else warn "Workspace $WS was not created by this installer; it stays."; fi
  fi
  local whole=0
  if in_csv resource-group "$what"; then
    rg_tag="$(az group show -n "$RG" --query "tags.\"$TAG_KEY\"" -o tsv 2>/dev/null)"
    if [ "$rg_tag" = "$TAG_VALUE" ]; then whole=1; else warn "Resource group $RG was not created by this installer; it stays."; fi
  fi
  if [ "$whole" -eq 1 ]; then
    say "  The resource group $RG and everything in it:"; az resource list -g "$RG" --query "[].[type,name]" -o tsv | sed 's/^/    /'
    confirm "delete the resource group $RG and everything in it" || { warn "Nothing removed."; return 5; }
    run_az group delete -n "$RG" --yes -o none && ok "Deleted resource group $RG" || { fail "Could not delete $RG; see $LOG."; return 1; }
    return 0
  fi
  local present=() here=() u
  for id in "${ids[@]+"${ids[@]}"}"; do az resource show --ids "$id" -o none 2>/dev/null && present+=("$id"); done
  for u in "${urls[@]+"${urls[@]}"}"; do az rest --method get --url "$u" -o none 2>/dev/null && here+=("$u"); done
  local n=$(( ${#present[@]} + ${#here[@]} ))
  [ "$n" -gt 0 ] || { ok "Nothing of that kind is here. Nothing to remove."; return 0; }
  say "  These will be deleted:"
  for u in "${here[@]+"${here[@]}"}"; do u="${u%%\?*}"; say "    ${u#*/workspaces/}"; done
  for id in "${present[@]+"${present[@]}"}"; do say "    ${id#/subscriptions/*/resourceGroups/}"; done
  confirm "delete $n item(s) in $RG" || { warn "Nothing removed."; return 5; }
  local failed=0
  for u in "${here[@]+"${here[@]}"}"; do log "az rest --method delete --url $u"; az rest --method delete --url "$u" -o none 2>>"$LOG" || { failed=1; fail "Could not delete ${u%%\?*}"; }; done
  for id in "${present[@]+"${present[@]}"}"; do run_az resource delete --ids "$id" -o none || { failed=1; fail "Could not delete $id"; }; done
  [ "$failed" -eq 0 ] && ok "Removed $n item(s)" || return 1
}

# ---------------------------------------------------------------------------------------------------------------------
# 9. Sentinel Discovery
# ---------------------------------------------------------------------------------------------------------------------
run_discovery() {
  local script="$HERE_DIR/../../azure-destination-sentinel-discovery/scripts/abstract-discovery-menu.sh" tmp
  if [ ! -f "$script" ]; then tmp="$(mktemp "${TMPDIR:-/tmp}/abstract-discovery-menu.XXXXXX")"; fetch "azure-destination-sentinel-discovery/scripts/abstract-discovery-menu.sh" "$tmp" || { fail "Could not download the Discovery menu."; return 1; }; script="$tmp"; fi
  local args=(--log "$LOG.discovery.log"); [ -n "$RG" ] && args+=(--resource-group "$RG"); [ -n "$WS" ] && args+=(--workspace "$WS")
  [ "$INTERACTIVE" -eq 0 ] && args+=(--non-interactive); [ "$YES" -eq 1 ] && args+=(--yes); is_url "$BASE" || args+=(--template-base "$BASE")
  bash "$script" "${args[@]}"
}

# ---------------------------------------------------------------------------------------------------------------------
# Lookups into the data
# ---------------------------------------------------------------------------------------------------------------------
vendor_row() { local l; for l in "${VENDORS[@]}"; do [ "${l%%|*}" = "$1" ] && { printf '%s' "$l"; return 0; }; done; return 1; }
family_known() { local l; for l in "${FAMILIES[@]}"; do [ "${l%%|*}" = "$1" ] && return 0; done; return 1; }
choice_label() { local l; for l in "${CHOICES[@]}"; do [ "${l%%|*}" = "$1" ] && { echo "$l" | cut -d'|' -f2; return; }; done; echo "$1"; }
piece_row() { local l; for l in "${PIECES[@]}"; do [ "${l%%|*}" = "$1" ] && { printf '%s' "$l"; return 0; }; done; return 1; }
piece_inputs() { piece_row "$1" | cut -d'|' -f6; }
piece_text() { local l; for l in "${PIECE_TEXT[@]}"; do [ "${l%%|*}" = "$1:$2" ] && { printf '%s' "${l#*|}"; return; }; done; }
piece_params() { local l; for l in "${PIECE_PARAMS_SPEC[@]}"; do case "$l" in "$1:"*) l="${l#*:}"; printf '%s\n' "${l%%|*}" ;; esac; done; }
piece_param() { local l; for l in "${PIECE_PARAMS_SPEC[@]}"; do case "$l" in "$1:$2|"*) printf '%s' "${l#*|}"; return ;; esac; done; }
piece_has_param() { piece_params "$1" | grep -qx "$2"; }
text() { local l; for l in "${TEXTS[@]}"; do [ "${l%%|*}" = "$1" ] && { printf '%s' "${l#*|}"; return; }; done; }

list_and_exit() {
  local l
  case "$1" in
    vendors) for l in "${VENDORS[@]}"; do IFS='|' read -r o lab f fo t n <<<"$l"; printf '%-24s %-40s family %-9s %s\n' "$o" "$lab" "$f" "$t"; done ;;
    families) for l in "${FAMILIES[@]}"; do printf '%-10s %s\n' "${l%%|*}" "${l#*|}"; done ;;
    asim) for l in "${ASIM_SCHEMAS[@]}"; do printf '%-16s %s\n' "${l%%|*}" "${l#*|}"; done ;;
    lake) for l in "${LAKE_CATS[@]}"; do printf '%-16s %s\n' "${l%%|*}" "${l#*|}"; done ;;
    pieces) for l in "${PIECES[@]}"; do IFS='|' read -r pid pg pl _ _ _ <<<"$l"; printf '%-38s %-9s %s\n' "$pid" "$pg" "$pl"; done ;;
    *) die_usage "--list takes vendors, families, asim, lake or pieces" ;;
  esac
  exit 0
}

# ---------------------------------------------------------------------------------------------------------------------
# The menu
# ---------------------------------------------------------------------------------------------------------------------
DEPLOYMENT="azure-destination-sentinel-solution"

run_action() {
  case "$1" in
    prereqs) check_prereqs ;;
    workspace) need_login; choose_subscription; choose_resource_group && choose_workspace ;;
    deploy) full_deploy 0 ;;
    piece) deploy_piece ;;
    settings) print_settings ;;
    check) check_worked ;;
    update) full_deploy 1 ;;
    remove) remove_created ;;
    discovery) run_discovery ;;
    *) die_usage "--action must be prereqs, workspace, deploy, piece, settings, check, update, remove or discovery" ;;
  esac
}

[ -n "$LIST" ] && list_and_exit "$LIST"
banner
log "start: base=$BASE interactive=$INTERACTIVE yes=$YES action=${ACTION:-menu}"
if [ -n "$ACTION" ]; then run_action "$ACTION"; rc=$?; log "end: $rc"; exit "$rc"; fi
[ "$INTERACTIVE" -eq 1 ] || die_usage "--non-interactive needs --action"
while :; do
  printf '\n%s\n' "${BOLD}What would you like to do?${OFF}  ${DIM}${RG:+resource group $RG}${WS:+, workspace $WS}${OFF}"
  printf '%s\n' "   1. Check prerequisites (sign-in, subscription, permissions, resource providers)" \
    "   2. Choose or create the resource group and workspace" \
    "   3. Full deployment (the same choices as the portal form)" \
    "   4. Deploy one piece (a vendor or family rule, a rule, a hunting query, the workbook, a playbook, Content hub, the Abstract destination)" \
    "   5. Print the Abstract settings" \
    "   6. Check it worked (tables receiving data, rule health, analytics rules)" \
    "   7. Rerun or update the full deployment" \
    "   8. Remove what this installer created" \
    "   9. Run Sentinel Discovery (inventory of a workspace)" \
    "   0. Quit"
  ask "Choose" "1" "^[0-9]$" "Type a number from 0 to 9."
  case "$REPLY_VALUE" in
    1) check_prereqs ;; 2) run_action workspace ;; 3) CHOICE=""; full_deploy 0 ;; 4) PIECE=""; deploy_piece ;; 5) print_settings ;;
    6) check_worked ;; 7) CHOICE=""; full_deploy 1 ;; 8) REMOVE_WHAT=""; remove_created ;; 9) run_discovery ;; 0) log "end: quit"; exit 0 ;;
  esac
done
