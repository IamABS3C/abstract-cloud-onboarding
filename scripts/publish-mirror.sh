#!/usr/bin/env bash
# Publish the public repo IamABS3C/abstract-cloud-templates from this repo's main.
#
#   bash scripts/publish-mirror.sh          # build, compare and commit in a temp clone; push nothing
#   bash scripts/publish-mirror.sh --push   # the same, then push
#
# Why each refusal exists:
#   - only main, clean, equal to origin/main: what is public must be what was reviewed;
#   - a fresh temporary clone every time: a stale local clone of the OLD private repo (whose history
#     holds customer names) once sat at the obvious path, its URL resolving to this public repo, and
#     only a rejected push stopped that history going public;
#   - the public repo's root commit must be the first clean publish: anything else is not our mirror.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

MIRROR_URL="https://github.com/IamABS3C/abstract-cloud-templates.git"
ROOT_COMMIT="ccbbb22b72b61857cc51a3f1ff354e96ceac07cf"   # the first publish, with no inherited history

die() { printf '\n  PUBLISH STOPPED: %s\n\n' "$*" >&2; exit 1; }

[ "$(git branch --show-current)" = main ] || die "not on main"
[ -z "$(git status --porcelain)" ] || die "the working tree has changes"
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "local main is not origin/main; git pull first"
head=$(git rev-parse --short HEAD)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bash scripts/venv-python.sh -m tools.templates publish --out "$work/build"

git clone -q "$MIRROR_URL" "$work/clone"
roots=$(git -C "$work/clone" rev-list --max-parents=0 HEAD)
[ "$roots" = "$ROOT_COMMIT" ] || die "the public repo's history does not start at the first clean publish ($ROOT_COMMIT)"

rsync -a --delete --exclude .git --exclude .abstract-mirror "$work/build/" "$work/clone/"
git -C "$work/clone" add -A
if git -C "$work/clone" diff --cached --quiet; then
  echo "The public repo already matches main $head. Nothing to publish."
  exit 0
fi
git -C "$work/clone" diff --cached --stat | tail -1
git -C "$work/clone" commit -q -m "Publish from abstract-cloud-onboarding $head"
# Each publish is tagged, so an Infrastructure Manager deployment can pin --git-source-ref to a tag that never moves
# (a branch deploys whatever was merged since). The UTC time comes first, so the tags sort in publish order (a bare
# commit hash sorts by its letters, and the last tag listed would not be the newest).
tag="release-$(date -u +%Y%m%dT%H%M%SZ)-$head"
git -C "$work/clone" tag "$tag"

if [ "${1:-}" = "--push" ]; then
  git -C "$work/clone" push -q origin main "refs/tags/$tag"
  echo "PUBLISHED main $head to $MIRROR_URL, tagged $tag"
else
  echo "Dry run: nothing pushed. Run again with --push to publish main $head."
fi
