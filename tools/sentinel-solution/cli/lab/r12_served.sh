#!/usr/bin/env bash
# abstract-sentinel 1.2.2: install the publish_destinations build the way a customer does, from a local web server, into a
# temporary HOME. Nothing is built from the checkout at run time and nothing is written to the real home folder except
# the Azure CLI's own sign-in cache, which AZURE_CONFIG_DIR points at (az keeps its tokens there).
#   r12_served.sh build  <dir>          python -m tools.templates.publish_destinations --out <dir>
#   r12_served.sh serve  <dir> <port>   serves <dir>/destinations/microsoft-sentinel/templates on 127.0.0.1:<port>; prints the pid
#   r12_served.sh install <port> <home> downloads install.sh to a file and runs that file with HOME, ABSTRACT_SENTINEL_HOME and
#                                       PSModulePath inside <home>; then prints the installed version
#   r12_served.sh run <port> <home> ARGS...  runs the installed launcher in that HOME with ARGS
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:$PATH
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
cmd="${1:-}"; shift || true

envs() {   # $1 port, $2 home: sets E, the whole environment of the customer's shell
  local h="$2"
  E=("HOME=$h" "ABSTRACT_SENTINEL_HOME=$h/.abstract-sentinel" "PSModulePath=$h/.local/share/powershell/Modules"
    "ABSTRACT_SENTINEL_BASE=http://127.0.0.1:$1" "AZURE_CONFIG_DIR=${AZURE_CONFIG_DIR:-$REAL_HOME/.azure}"
    "XDG_CONFIG_HOME=$h/.config" "XDG_DATA_HOME=$h/.local/share" "XDG_CACHE_HOME=$h/.cache" "NO_COLOR=1"
    "PATH=$h/.local/bin:$PATH" "TMPDIR=$h/tmp" "ABSTRACT_SENTINEL_NO_TTY=1" "TERM=xterm-256color"
    "ABSTRACT_SENTINEL_PROTECTED_GROUPS=${ABSTRACT_SENTINEL_PROTECTED_GROUPS:-abstract-sentinel-solution-lab}")
  # An Abstract key for this run only, passed through from the caller's environment (never on a command line).
  if [ -n "${ABSTRACT_API_KEY:-}" ]; then E+=("ABSTRACT_API_KEY=$ABSTRACT_API_KEY"); fi
}
REAL_HOME="${REAL_HOME:-$HOME}"

case "$cmd" in
  build)
    cd "$REPO" && bash scripts/venv-python.sh -m tools.templates.publish_destinations --out "$1" ;;
  serve)
    root="$1/destinations/microsoft-sentinel/templates"; [ -f "$root/_cli/abstract-sentinel/install.sh" ] || { echo "no build in $1"; exit 1; }
    python3 -m http.server "$2" --bind 127.0.0.1 --directory "$root" >/dev/null 2>&1 &
    echo "$!" ;;
  install)
    port="$1"; h="$2"; mkdir -p "$h/tmp" "$h/.local/share/powershell/Modules"
    curl -fsS "http://127.0.0.1:$port/_cli/abstract-sentinel/install.sh" -o "$h/install.sh" || exit 1
    envs "$port" "$h"; env -i "${E[@]}" ABSTRACT_SENTINEL_NO_START=1 bash "$h/install.sh" ;;
  run)
    port="$1"; h="$2"; shift 2
    envs "$port" "$h"; env -i "${E[@]}" "$h/.local/bin/abstract-sentinel" "$@" ;;
  *) sed -n 2,12p "$0"; exit 2 ;;
esac
