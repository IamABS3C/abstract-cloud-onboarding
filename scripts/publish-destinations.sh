#!/usr/bin/env bash
# Publish the destination kits to the public repo IamABS3C/absec-destinations from this repo's main.
#
#   bash scripts/publish-destinations.sh          # build, gate, compare and commit in a temp clone; push nothing
#   bash scripts/publish-destinations.sh --push   # the same, then push and tag
#
# What goes where is tools/templates/homes.json. Only the BUILT paths (destinations/, shared/brand/) are replaced; the
# public repo's own frame (README, site/, .github/, shared/site-kit/, LICENSE, SECURITY.md, CHANGELOG.md) is reviewed
# there and kept. The gates then run over the WHOLE resulting tree, so a README or site page with a broken Deploy to
# Azure link, an internal host, a tenant id or a restricted name stops the publish too.
#
# Same refusals as publish-mirror.sh, for the same reasons:
#   - only main, clean, equal to origin/main: what is public must be what was reviewed;
#   - a fresh temporary clone every time, never a local checkout;
#   - the public repo's root commit must be the one recorded below.
# Lists the gates read (never committed): LEAK_NAME_PATTERNS or export/.public-deny-names (restricted names),
# LEAK_TENANT_IDS or export/.public-deny-tenants (Abstract tenant ids), optional LEAK_EXTRA_NAMES_FILE.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

DEST_URL="https://github.com/IamABS3C/absec-destinations.git"
ROOT_COMMIT="3ce6a93eb5756c9c86e091152add3eab5f55426d"   # the first publish, 2026-12-05

die() { printf '\n  PUBLISH STOPPED: %s\n\n' "$*" >&2; exit 1; }

[ "$(git branch --show-current)" = main ] || die "not on main"
[ -z "$(git status --porcelain)" ] || die "the working tree has changes"
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "local main is not origin/main; git pull first"
head=$(git rev-parse --short HEAD)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bash scripts/venv-python.sh -m tools.templates.publish_destinations --out "$work/build"

git clone -q "$DEST_URL" "$work/clone"
roots=$(git -C "$work/clone" rev-list --max-parents=0 HEAD 2>/dev/null || true)
[ "$roots" = "$ROOT_COMMIT" ] || die "the public repo's history does not start at the recorded first publish ($ROOT_COMMIT)"

# Replace only the built paths; everything else in the public repo is its own reviewed frame.
for p in destinations shared/brand; do
  mkdir -p "$work/clone/$p"
  rsync -a --delete "$work/build/$p/" "$work/clone/$p/"
done

bash scripts/venv-python.sh -m tools.templates.publish_destinations --check-tree "$work/clone" \
  || die "the gates refused the tree (above); nothing was committed"

git -C "$work/clone" add -A
if git -C "$work/clone" diff --cached --quiet; then
  echo "The destinations repo already matches main $head. Nothing to publish."
  exit 0
fi
git -C "$work/clone" diff --cached --stat | tail -1
msg="Publish destination kits from abstract-cloud-onboarding $head."
[ -z "${PUBLISH_TRAILER:-}" ] || msg="$msg

$PUBLISH_TRAILER"
git -C "$work/clone" commit -q -m "$(printf '%b' "$msg")"
tag="release-$(date -u +%Y%m%dT%H%M%SZ)-$head"
git -C "$work/clone" tag "$tag"

if [ "${1:-}" = "--push" ]; then
  git -C "$work/clone" push -q origin main "refs/tags/$tag"
  echo "PUBLISHED main $head to $DEST_URL, tagged $tag"
else
  echo "Dry run: nothing pushed. Run again with --push to publish main $head."
fi
