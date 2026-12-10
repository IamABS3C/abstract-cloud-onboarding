#!/usr/bin/env bash
# abstract-sentinel 1.2.2 as a customer gets it, each part in its own temporary HOME (HOME, ABSTRACT_SENTINEL_HOME and
# PSModulePath inside it). The Azure CLI keeps its sign-in in the real ~/.azure (AZURE_CONFIG_DIR); nothing else is read
# from or written to the real home folder, which the last part checks.
#   r12_customer.sh <port> <work dir>
#   1. install: install.sh from the served publish_destinations build, downloaded to a file and run
#   2. update: 1.2.1 from its public tag (install.sh of abstract-sentinel-v1.2.1, checked against the release's
#      manifest.json.sha256), then `update --base <served 1.2.2>`
#   3. discovery assessment and discovery compare, read-only, on the lab workspace, from the updated install
#   4. every file under the real HOME changed since the start, outside ~/Library, ~/.azure, ~/.claude and this checkout
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
PORT="$1"; W="$2"; mkdir -p "$W"; REAL="$HOME"
MARK="$W/started"; touch "$MARK"; sleep 1
SUB=507fb9e4-adf6-4813-aee4-793198e23390; RG=abstract-sentinel-solution-lab
WS=$(az monitor log-analytics workspace list -g "$RG" --query "[0].name" -o tsv)
envs() {   # $1 home, $2 base (empty: the release's own address)
  E=("HOME=$1" "ABSTRACT_SENTINEL_HOME=$1/.abstract-sentinel" "PSModulePath=$1/.local/share/powershell/Modules"
    "AZURE_CONFIG_DIR=$REAL/.azure" "XDG_CONFIG_HOME=$1/.config" "XDG_DATA_HOME=$1/.local/share" "XDG_CACHE_HOME=$1/.cache"
    "NO_COLOR=1" "PATH=$1/.local/bin:$PATH" "TMPDIR=$1/tmp" "ABSTRACT_SENTINEL_NO_TTY=1" "TERM=xterm-256color")
  if [ -n "$2" ]; then E+=("ABSTRACT_SENTINEL_BASE=$2"); fi
}
newhome() { rm -rf "$1"; mkdir -p "$1/tmp" "$1/.local/share/powershell/Modules" "$1/work"; }

echo "== 1. install from the served 1.2.2"
H1="$W/home-install"; newhome "$H1"
curl -fsS "http://127.0.0.1:$PORT/_cli/abstract-sentinel/install.sh" -o "$H1/install.sh" || exit 1
envs "$H1" "http://127.0.0.1:$PORT"; (cd "$H1/work" && env -i "${E[@]}" ABSTRACT_SENTINEL_NO_START=1 bash "$H1/install.sh") 2>&1 | tail -3
(cd "$H1/work" && env -i "${E[@]}" "$H1/.local/bin/abstract-sentinel" version)

echo "== 2. 1.2.1 from its public tag, then update to the served 1.2.2"
H2="$W/home-update"; newhome "$H2"
curl -fsSL "https://raw.githubusercontent.com/IamABS3C/absec-destinations/abstract-sentinel-v1.2.1/destinations/microsoft-sentinel/templates/_cli/abstract-sentinel/install.sh" -o "$H2/install.sh" || exit 1
envs "$H2" ""; (cd "$H2/work" && env -i "${E[@]}" ABSTRACT_SENTINEL_NO_START=1 bash "$H2/install.sh") 2>&1 | tail -3
(cd "$H2/work" && env -i "${E[@]}" "$H2/.local/bin/abstract-sentinel" version)
(cd "$H2/work" && env -i "${E[@]}" "$H2/.local/bin/abstract-sentinel" update --yes --non-interactive --base "http://127.0.0.1:$PORT") 2>&1 | grep -vE '^\s*$|^ *[_o^#"]' | tail -8
(cd "$H2/work" && env -i "${E[@]}" "$H2/.local/bin/abstract-sentinel" version)
ls "$H2/.local/share/powershell/Modules/AbstractSentinel"

echo "== 3. discovery assessment and compare, read-only, on $RG/$WS, from the updated install"
F=(--subscription "$SUB" --resource-group "$RG" --workspace "$WS" --days 7 --non-interactive --output-folder "$H2/discovery")
(cd "$H2/work" && env -i "${E[@]}" "$H2/.local/bin/abstract-sentinel" discovery assessment "${F[@]}") 2>&1 | grep -E 'OK|CHECK|ERROR|FAIL|Wrote|Reads' | tail -6
(cd "$H2/work" && env -i "${E[@]}" "$H2/.local/bin/abstract-sentinel" discovery compare "${F[@]}") 2>&1 | grep -E 'OK|CHECK|ERROR|FAIL|Wrote|Reads|Prices' | tail -6
find "$H2/discovery" -maxdepth 2 -type f | sed "s#$W#<work>#" | sort

echo "== 4. files changed under the real HOME since the start (outside ~/Library, ~/.azure, ~/.claude and this checkout)"
find "$REAL" -xdev \( -path "$REAL/Library" -o -path "$REAL/.azure" -o -path "$REAL/.claude" -o -path "$REPO" -o -path "$REAL/.Trash" \) -prune -o -type f -newer "$MARK" -print 2>/dev/null | sed "s#$REAL#~#" | head -50
echo "abstract-sentinel files among them:"
find "$REAL" -xdev \( -path "$REAL/Library" -o -path "$REAL/.azure" -o -path "$REAL/.claude" -o -path "$REPO" \) -prune -o -newer "$MARK" -print 2>/dev/null | grep -ciE 'abstract-sentinel|AbstractSentinel'
