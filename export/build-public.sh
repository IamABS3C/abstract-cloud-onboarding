#!/usr/bin/env bash
# Generate the customer-facing repository from this master.
#
#   ./export/build-public.sh [--out DIR] [--push]
#
# The master is private and holds everything: competitive reviews, design critiques,
# internal audits, Notion registries, engagement notes. The customer-facing repo must
# hold ONLY deployable artifacts plus the documentation that explains them.
#
# This script is the single definition of that boundary. It is deny-list driven and
# ends with a gate that FAILS rather than warns. Never hand-curate the public repo —
# change the lists here and re-run, so the boundary is reviewable and repeatable.
set -euo pipefail

MASTER="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$HOME/Documents/GitHub/abstract-cloud-templates"
DO_PUSH=0
CLOUD=""            # empty = all clouds (the consolidated repo)
while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --push) DO_PUSH=1; shift ;;
    --cloud) CLOUD="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

# ONE PUBLISHER OF RECORD. abstract-cloud-templates is built by `python -m tools.templates
# publish`, whose tracked-file allowlist is its boundary; this script's deny-list copy is not. So
# refuse any output whose git repository (OUT itself, or the repository enclosing the nearest
# folder of it that exists) has a remote, fetch or push, that is links.MIRROR. That covers the
# default OUT above, the old clone of that repository, and the target --push would push to.
MIRROR="$(sed -nE 's/^MIRROR = "([^"]+)"$/\1/p' "$MASTER/tools/templates/links.py")"
[ -n "$MIRROR" ] || { echo "cannot read MIRROR from tools/templates/links.py; refusing to run" >&2; exit 1; }
remote_repo() {  # owner/repo, lowercased, of a GitHub remote URL (https, ssh or scp form)
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]' \
    | sed -E 's#^(https?://|ssh://)?([^@/]+@)?github\.com[:/]+##; s#/+$##; s#\.git$##'
}
refuse_mirror_out() {
  local probe="$OUT" url mirror_lc
  mirror_lc="$(printf '%s' "$MIRROR" | tr '[:upper:]' '[:lower:]')"
  while [ ! -d "$probe" ] && [ "$probe" != "/" ] && [ "$probe" != "." ]; do probe="$(dirname "$probe")"; done
  git -C "$probe" rev-parse --git-dir >/dev/null 2>&1 || return 0
  while IFS= read -r url; do
    if [ -n "$url" ] && [ "$(remote_repo "$url")" = "$mirror_lc" ]; then
      echo "refusing to export into $OUT: its git remote $url is $MIRROR, and" \
           "abstract-cloud-templates is built by python -m tools.templates publish" >&2
      exit 1
    fi
  done < <(for r in $(git -C "$probe" remote); do
             git -C "$probe" remote get-url --all "$r"; git -C "$probe" remote get-url --push --all "$r"
           done)
}
refuse_mirror_out
# Pushing publishes: RELEASE_PAUSED stops it like every other release route. Run from the master,
# because the guard finds RELEASE_PAUSED at the root of the repository it is run in.
if [ "$DO_PUSH" = "1" ]; then
  ( cd "$MASTER" && bash scripts/require-release-unpaused.sh ) || exit 1
fi

if [ "$CLOUD" = "azure" ]; then
  echo "azure is published from templates/azure by python -m tools.templates publish"
  exit 0
fi
case "${CLOUD:-all}" in
  all|aws|gcp|oci) : ;;
  *) echo "--cloud must be one of: aws gcp oci" >&2; exit 2 ;;
esac

say() { printf '%s\n' "$*"; }

# ─────────────────────────────────────────────────────────────────────────────
# 1. WHAT SHIPS. Anything not listed here does not reach the public repo.
# ─────────────────────────────────────────────────────────────────────────────
INCLUDE_DIRS=(
  corpus            # the source of truth
  templates         # deployable IaC, all three clouds
  generators        # corpus -> surfaces
  ci                # the validation gate
  assets            # diagrams referenced by docs
)
# NB: README.md is NOT copied from the master — the master's README describes the
# internal Notion sync, dist/ and OCI, none of which ship. The public README is a
# distinct authored artifact at export/public-README.md.
INCLUDE_FILES=(
  requirements.txt LICENSE SECURITY.md CONTRIBUTING.md .editorconfig .gitignore
)

# Docs are opt-IN one file at a time: docs/ is where internal material accumulates.
INCLUDE_DOCS=(
  CANONICAL-SOURCES.md      # which upstream source is authoritative per claim
  EXTERNAL-LANDSCAPE.md     # vendor/OSS landscape, all publicly citable
  IMAGE-SOURCING.md         # provenance rules for diagrams
  NAMING.md                 # the naming convention for every template
)

# ─────────────────────────────────────────────────────────────────────────────
# 2. WHAT NEVER SHIPS, even if it lands inside an included directory.
# ─────────────────────────────────────────────────────────────────────────────
DENY_PATHS=(
  'docs/design'                       # internal design critiques, local paths
  'docs/reviews'                      # raw lens output, competitive intel
  'docs/CONSOLIDATION.md'             # internal audit: named individuals, Notion ids
  'docs/CROSS-SESSION-CONTRACT.md'    # internal process doc, Notion ids
  'docs/ROADMAP.md'                   # internal planning
  'generators/notion-registry.json'   # private Notion workspace ids
  'dist'                              # generated, carries Notion page ids
  '.claude'
  '.remember'
  '.venv'
  '.github/workflows/notion-sync.yml' # pushes to a private workspace
  'export'                            # this script and its deny lists
  'generators/_assets.json'           # generated build payload (base64 blobs + every template)
)
# Directory names removed wherever they appear (matched on the directory name only).
DENY_DIRNAMES=( '.terraform' '__pycache__' 'forwarder-deploy' )
# File names removed wherever they appear. These are -name patterns, NOT paths —
# never put a path pattern here: basename('*/x/*') is '*', which would match every
# file in the tree and delete it.
DENY_FILENAMES=( '*.tfvars' '*.tfstate' '*.tfstate.backup' '*.pyc' '.DS_Store' '._*' '.env' )

# ─────────────────────────────────────────────────────────────────────────────
# 3. IDENTIFIER SCRUB — applied to every shipped text file.
# ─────────────────────────────────────────────────────────────────────────────
scrub_file() {
  python3 - "$1" <<'PY'
import re, sys, pathlib
p = pathlib.Path(sys.argv[1])
try:
    s = p.read_text()
except Exception:
    sys.exit(0)
o = s
# absolute local paths
s = re.sub(r'/Users/[A-Za-z0-9._-]+/[^\s`\'")\]]*', '<local-path>', s)
# Notion object ids (workspace-internal)
s = re.sub(r'\b[0-9a-f]{8}-e2a2-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', 'redacted', s)
# Abstract per-tenant assume-role accounts
for acct in ('027053844615','489287384955','442767638729','710271909689','295850666816'):
    s = s.replace(acct, '111122223333')
if s != o:
    p.write_text(s)
    print(p)
PY
}

# ─────────────────────────────────────────────────────────────────────────────
say "=== 1. staging  $OUT"
GITDIR_BACKUP=""
if [ -d "$OUT/.git" ]; then
  GITDIR_BACKUP="$(mktemp -d)/git"
  mv "$OUT/.git" "$GITDIR_BACKUP"          # keep history + remote across a rebuild
fi
rm -rf "$OUT"; mkdir -p "$OUT"
[ -n "$GITDIR_BACKUP" ] && mv "$GITDIR_BACKUP" "$OUT/.git"

for d in "${INCLUDE_DIRS[@]}";  do [ -d "$MASTER/$d" ] && cp -R "$MASTER/$d" "$OUT/"; done
for f in "${INCLUDE_FILES[@]}"; do [ -f "$MASTER/$f" ] && cp "$MASTER/$f" "$OUT/"; done
mkdir -p "$OUT/docs"
for f in "${INCLUDE_DOCS[@]}";  do [ -f "$MASTER/docs/$f" ] && cp "$MASTER/docs/$f" "$OUT/docs/"; done

# the public-facing README is generated from the app catalog; refuse to ship a stale one
python3 "$MASTER/app/catalog/build_catalog.py" >/dev/null || { say "    FAIL: the catalog does not build"; exit 1; }
python3 "$MASTER/export/gen_public_readmes.py" --check || { say "    FAIL: export/public-README*.md are stale; run export/gen_public_readmes.py and commit"; exit 1; }
# the public-facing README is authored, not inherited
README_SRC="$MASTER/export/public-README.md"
[ -n "$CLOUD" ] && [ -f "$MASTER/export/public-README-$CLOUD.md" ] \
  && README_SRC="$MASTER/export/public-README-$CLOUD.md"
if [ -f "$README_SRC" ]; then
  cp "$README_SRC" "$OUT/README.md"
  say "    installed authored public README ($(basename "$README_SRC"))"
else
  say "    FAIL: export/public-README.md missing — refusing to ship the master README"
  exit 1
fi

say "=== 2. applying deny lists"
for p in "${DENY_PATHS[@]}"; do
  [ -e "$OUT/$p" ] && { rm -rf "$OUT/$p"; say "    removed $p"; }
done
for d in "${DENY_DIRNAMES[@]}"; do
  # -type d and an exact name: cannot degenerate into matching everything
  while IFS= read -r -d '' hit; do
    rm -rf "$hit"; say "    removed dir  ${hit#$OUT/}"
  done < <(find "$OUT" -path "$OUT/.git" -prune -o -type d -name "$d" -print0 2>/dev/null)
done
for f in "${DENY_FILENAMES[@]}"; do
  case "$f" in
    */*) say "    REFUSING deny-filename with a slash: $f"; exit 2 ;;
    '*')  say "    REFUSING bare-* deny-filename"; exit 2 ;;
  esac
  while IFS= read -r -d '' hit; do
    rm -f "$hit"
  done < <(find "$OUT" -path "$OUT/.git" -prune -o -type f -name "$f" -print0 2>/dev/null)
done
# --cloud <name>: build a repo FOR THAT CLOUD'S CUSTOMERS.
# Not a slice of the master. A customer cloning this wants templates and the docs
# that explain them -- not the corpus, the Notion generators, or a second LICENSE
# three directories down. Everything else is stripped and the tree is FLATTENED so
# the templates sit at the root, not under templates/<cloud>/[terraform/].
if [ -n "$CLOUD" ]; then
  say "    building a customer repo for: $CLOUD"
  # 0. the diagrams its README shows, from the app catalog (the README is generated from it too)
  python3 - "$MASTER" "$OUT" "$CLOUD" <<'PYD'
import json, pathlib, shutil, sys
master, out, cloud = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
cat = json.loads((master / "app/.build/data/catalog.json").read_text())
dest = out / "images/diagrams"; dest.mkdir(parents=True, exist_ok=True)
n = 0
for e in cat["entries"]:
    if e["cloud"] == cloud and e.get("diagram"):
        png = master / pathlib.Path(e["diagram"]).with_suffix(".png")
        if png.is_file():
            shutil.copy2(png, dest / png.name); n += 1
print(f"      copied {n} diagrams to images/diagrams/")
PYD

  # 1. drop every other cloud
  for c in aws azure gcp oci; do
    [ "$c" = "$CLOUD" ] && continue
    rm -rf "$OUT/templates/$c" "$OUT/corpus/$c"
  done

  # 2. drop master-only machinery -- meaningless in a customer's checkout
  for d in corpus ci generators assets docs; do
    rm -rf "$OUT/$d"
  done
  rm -f "$OUT/requirements.txt"
  say "      removed corpus/ ci/ generators/ assets/ docs/ requirements.txt"

  # 3. flatten. GCP nests one deeper because its tree is templates/gcp/terraform/.
  SRC="$OUT/templates/$CLOUD"
  [ -d "$SRC/terraform" ] && [ "$CLOUD" = "gcp" ] && SRC="$SRC/terraform"
  if [ -d "$SRC" ]; then
    # move everything up, but never clobber the authored root files
    while IFS= read -r -d '' item; do
      base="$(basename "$item")"
      case "$base" in
        README.md|LICENSE|CONTRIBUTING.md|SECURITY.md|.editorconfig|.gitignore)
          rm -rf "$item"; continue ;;      # the authored root copies win
      esac
      rm -rf "$OUT/$base"
      mv "$item" "$OUT/$base"
    done < <(find "$SRC" -mindepth 1 -maxdepth 1 -print0)
    rm -rf "$OUT/templates"
    say "      flattened $SRC -> repo root"

    # 4. rewrite every path reference to match the flattened layout, or the README
    #    and the Cloud Shell / Deploy buttons all point at directories that no
    #    longer exist in this repo.
    python3 - "$OUT" "$CLOUD" <<'PYX'
import pathlib, re, sys
out, cloud = pathlib.Path(sys.argv[1]), sys.argv[2]
prefixes = {
    "gcp":   ["templates/gcp/terraform/", "templates/gcp/"],
    "aws":   ["templates/aws/"],
}[cloud]
exts = {".md", ".yml", ".yaml", ".json", ".tf", ".bicep", ".sh", ".ps1", ".hcl", ".tfvars", ".txt"}
n = 0
for f in out.rglob("*"):
    if not f.is_file() or ".git/" in str(f) or f.suffix not in exts:
        continue
    try:
        t = f.read_text()
    except Exception:
        continue
    o = t
    for pre in prefixes:
        t = t.replace(pre, "")
    if t != o:
        f.write_text(t); n += 1
print(f"      rewrote flattened paths in {n} file(s)")
PYX
  fi
  # Keep exactly the diagrams the RETAINED corpus still references. Filename
  # prefixes lie: gcs-pubsub-notifications.png belongs to a gcp node.
  if [ -d "$OUT/assets/diagrams" ]; then
    python3 - "$OUT" <<'PYX'
import pathlib, re, sys
out = pathlib.Path(sys.argv[1])
refs = set()
for f in (out/'corpus').rglob('*.yml'):
    for m in re.finditer(r'assets/diagrams/([A-Za-z0-9._-]+)', f.read_text()):
        refs.add(m.group(1))
removed = 0
for img in (out/'assets/diagrams').iterdir():
    if img.is_file() and img.name not in refs:
        img.unlink(); removed += 1
print(f"    diagrams: kept {len(refs)} referenced, removed {removed}")
PYX
  fi
fi

# The consolidated repo keeps templates/gcp/terraform/, so its Cloud Shell links must clone
# THIS repo, not abstract-gcp-templates (whose tree is flattened); otherwise the workspace path
# does not exist in the repo Cloud Shell clones.
if [ -z "$CLOUD" ]; then
  grep -rl "cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates" "$OUT" --include='*.md' 2>/dev/null | while IFS= read -r f; do
    sed -i.bak 's#cloudshell_git_repo=https://github.com/IamABS3C/abstract-gcp-templates#cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates#g' "$f" && rm -f "$f.bak"
  done
fi
# the Notion registry ships only as a blank template
if [ -z "$CLOUD" ] && [ -f "$MASTER/generators/notion-registry.json" ] && [ -d "$OUT/generators" ]; then
  python3 - "$MASTER/generators/notion-registry.json" "$OUT/generators/notion-registry.example.json" <<'PY'
import json,sys
def blank(o):
    if isinstance(o,dict):  return {k:blank(v) for k,v in o.items()}
    if isinstance(o,list):  return [blank(v) for v in o]
    return "" if isinstance(o,str) else o
json.dump(blank(json.load(open(sys.argv[1]))), open(sys.argv[2],"w"), indent=2)
PY
  say "    generated generators/notion-registry.example.json"
fi

say "=== 3. scrubbing identifiers"
n=0
while IFS= read -r -d '' f; do
  out="$(scrub_file "$f")"; [ -n "$out" ] && n=$((n+1))
done < <(find "$OUT" -path "$OUT/.git" -prune -o -type f \
   \( -name '*.md' -o -name '*.yml' -o -name '*.yaml' -o -name '*.json' -o -name '*.tf' \
      -o -name '*.bicep' -o -name '*.py' -o -name '*.sh' -o -name '*.ps1' -o -name '*.hcl' \
      -o -name '*.tfvars' -o -name '*.example' -o -name '*.txt' -o -name '*.xml' \
      -o -name '*.html' \) -print0)
# NB: .svg and .drawio are deliberately NOT scrubbed — they embed base64 fonts and images,
# and a regex rewrite can corrupt them. The gate still SCANS them, so a real leak there
# fails the export and gets fixed in the master instead of silently rewritten.
say "    files rewritten: $n"

# ─────────────────────────────────────────────────────────────────────────────
say "=== 4. GATE — these are errors, not warnings"
# EVERY text-bearing type, not just the ones the scrub rewrites. An SVG, a .drawio or a
# .html carries prose that reaches a reader just as directly as a .md does; scanning only
# the scrubbed types leaves those completely unchecked.
FILES="$(find "$OUT" -path "$OUT/.git" -prune -o -type f \
   \( -name '*.md' -o -name '*.yml' -o -name '*.yaml' -o -name '*.json' -o -name '*.tf' \
      -o -name '*.bicep' -o -name '*.py' -o -name '*.sh' -o -name '*.ps1' -o -name '*.hcl' \
      -o -name '*.svg' -o -name '*.drawio' -o -name '*.html' -o -name '*.txt' \
      -o -name '*.csv' -o -name '*.xml' -o -name '*.tfvars' -o -name '*.example' \) -print)"
fail=0
gate() {
  local what="$1"; shift
  local hits
  # Strip base64 data: payloads before matching. A random "jUUl" inside PNG data
  # matched a restricted name and refused an otherwise-clean export; a gate that
  # fires on noise stops being read.
  hits=""
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    if sed -E 's/data:[a-zA-Z/+-]+;base64,[A-Za-z0-9+/=]+/<b64>/g' "$f" 2>/dev/null \
       | grep -qI "$@" 2>/dev/null; then
      case "$f" in *check-leaks.sh) ;; *) hits="$hits$f"$'\n' ;; esac
    fi
  done <<< "$FILES"
  hits="$(printf '%s' "$hits" | sed '/^$/d')"
  if [ -n "$hits" ]; then
    say "    FAIL: $what"; printf '%s\n' "$hits" | sed 's/^/           /'; fail=1
  else
    say "    ok:   $what"
  fi
}
# Customer names come from an out-of-band list so this file never names customers.
NAMES_FILE="${LEAK_NAMES_FILE:-$MASTER/export/.public-deny-names}"
# Word-anchored: base64-embedded fonts and images inside SVG/drawio otherwise produce
# coincidental case-insensitive substring matches, which train people to ignore the gate.
NAMES_RAW=""
if [ -n "${LEAK_NAME_PATTERNS:-}" ]; then
  NAMES_RAW="$LEAK_NAME_PATTERNS"; NAMES_SRC="env list"
elif [ -f "$NAMES_FILE" ]; then
  NAMES_RAW="$(paste -sd'|' "$NAMES_FILE")"; NAMES_SRC="file list"
fi
if [ -n "$NAMES_RAW" ]; then
  gate "restricted names ($NAMES_SRC)" -iE "[^A-Za-z0-9]($NAMES_RAW)[^A-Za-z0-9]"
else
  say "    FAIL: no restricted-name list (export/.public-deny-names or LEAK_NAME_PATTERNS)"
  fail=1
fi
gate "private keys"        -E  'BEGIN [A-Z ]*PRIVATE KEY'
gate "service-account json" -E '"type"[[:space:]]*:[[:space:]]*"service_account"'
gate "enrollment tokens"   -iE 'enrollment token'
gate "slack/aws tokens"    -E  'xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}'
gate "bearer tokens"       -iE 'Authorization:[[:space:]]*Bearer[[:space:]]+[A-Za-z0-9._-]{20,}'
gate "local paths"         -F  '/Users/'
gate "notion object ids"   -E  '[0-9a-f]{8}-e2a2-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
gate "abstract acct ids"   -E  '027053844615|489287384955|442767638729|710271909689|295850666816'

big="$(find "$OUT" -path "$OUT/.git" -prune -o -type f -size +90M -print 2>/dev/null || true)"
if [ -n "$big" ]; then say "    FAIL: file over 90 MB"; printf '%s\n' "$big" | sed 's/^/           /'; fail=1
else say "    ok:   no file over 90 MB"; fi

if [ "$fail" != "0" ]; then
  say ""
  say "EXPORT REFUSED. Fix the source in the master, or add a deny entry in this script."
  exit 1
fi

say "=== 5. corpus validation in the exported tree"
if [ -n "$CLOUD" ]; then
  say "    skipped -- per-cloud repos carry no corpus; the master validates it"
elif [ -f "$OUT/ci/validate_corpus.py" ]; then
  if ! ( cd "$OUT" && python3 ci/validate_corpus.py 2>&1 | tail -6 | sed 's/^/    /'; exit "${PIPESTATUS[0]}" ); then
    say ""
    say "EXPORT REFUSED: the exported tree fails its own corpus validation."
    exit 1
  fi
fi

say "=== 6. result"
say "    files: $(find "$OUT" -type f -not -path "$OUT/.git/*" | wc -l | tr -d ' ')"
say "    out:   $OUT"

if [ "$DO_PUSH" = "1" ]; then
  say "=== 7. commit + push"
  ( cd "$OUT"
    git add -A
    if git diff --cached --quiet; then
      say "    no changes to commit"
    else
      git commit -q -m "Regenerate the customer-facing export from the master corpus"
      git push 2>&1 | tail -2 | sed 's/^/    /'
    fi )
fi
