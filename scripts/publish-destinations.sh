#!/usr/bin/env bash
# Publish the destination kits to the public repo IamABS3C/absec-destinations from this repo's main.
#
#   bash scripts/publish-destinations.sh          # build, gate, compare and commit in a temp clone; push nothing
#   bash scripts/publish-destinations.sh --push   # the same, then push and tag; a new installer version is tagged and
#                                                 # released (it asks) before main moves, and checked after (docs/RELEASING.md 3)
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

# The installer (abstract-sentinel): main's install.sh names one version and installs that version's tag, checked against
# its release asset. A version is released before main may name it, and a released version never changes.
py() { bash scripts/venv-python.sh "$@"; }
iver=$(sed -n 's|^RAW_PATH="[^"]*/abstract-sentinel-v\([0-9][0-9A-Za-z.-]*\)/.*|\1|p' "$work/clone/destinations/microsoft-sentinel/templates/_cli/abstract-sentinel/install.sh")
[ -n "$iver" ] || die "the built install.sh names no installer version"
itag="abstract-sentinel-v$iver"
istate=$(py tools/sentinel-solution/cli/release_check.py state) \
  || die "the installer's files changed but its version did not: $itag already serves other files (above). Bump tools/sentinel-solution/cli/src/VERSION"
echo "Installer $iver: $istate"

git -C "$work/clone" add -A
if git -C "$work/clone" diff --cached --quiet; then
  echo "The destinations repo already matches main $head. Nothing to publish."
  [ "${1:-}" != "--push" ] || py tools/sentinel-solution/cli/release_check.py published \
    || die "main names an installer version whose release is incomplete (above)"
  exit 0
fi
git -C "$work/clone" diff --cached --stat | tail -1
msg="Publish destination kits from abstract-cloud-onboarding $head."
[ -z "${PUBLISH_TRAILER:-}" ] || msg="$msg

$PUBLISH_TRAILER"
git -C "$work/clone" commit -q -m "$(printf '%b' "$msg")"
tag="release-$(date -u +%Y%m%dT%H%M%SZ)-$head"
git -C "$work/clone" tag "$tag"

if [ "${1:-}" != "--push" ]; then
  [ "$istate" = released ] || echo "With --push: tag $itag is pushed alone, the release is made (it asks), checked, and only then main moves."
  echo "Dry run: nothing pushed. Run again with --push to publish main $head."
  exit 0
fi

# 1. A new installer version: its tag first, on this commit, while main still names the released version, so no customer
#    can reach the new install.sh before its release exists. Then the release, a typed confirmation in release_cli.py.
if [ "$istate" != released ]; then
  if [ "$istate" = new ]; then
    git -C "$work/clone" tag "$itag"
    git -C "$work/clone" push -q origin "refs/tags/$itag"
    echo "Pushed tag $itag (main not moved yet)."
  fi
  py tools/sentinel-solution/cli/release_cli.py --publish \
    || die "the release $itag was not made, so main not moved: customers still get the released version. Run this again to finish"
  py tools/sentinel-solution/cli/release_check.py check "$iver" \
    || die "the release $itag is incomplete (above), so main not moved"
fi

# 2. Main, now that every version it can name is released.
git -C "$work/clone" push -q origin main "refs/tags/$tag"
echo "PUBLISHED main $head to $DEST_URL, tagged $tag"

# 3. After the push: the version main's install.sh names (waiting out GitHub's raw cache) has its tag, asset and manifest.
py tools/sentinel-solution/cli/release_check.py published --wait 600 \
  || die "main is pushed, but the installer version it names is not fully released (above): the one-line start fails until it is"
