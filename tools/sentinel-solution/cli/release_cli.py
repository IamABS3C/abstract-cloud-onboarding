"""Publish a release of abstract-sentinel to the public repository: the tag abstract-sentinel-v<VERSION> and its GitHub
release with one asset, manifest.json.sha256 (written by build_cli.py into cli/release/). The installer's starts and its
update read the files of that tag and refuse a manifest that does not match this asset.

  python tools/sentinel-solution/cli/release_cli.py            print what it would do (nothing changes)
  python tools/sentinel-solution/cli/release_cli.py --publish  create the release on the public repository (asks first)

The tag must already be on the public repository, pushed by the mirror publish, with these very files: the script checks
that the manifest served at the tag hashes to the asset before it uploads it.
"""
import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_cli as bc  # noqa: E402


def notes(version: str) -> str:
    """The release notes: the version's section of CHANGELOG.md, under one line that says what the asset is for."""
    text = (HERE / "CHANGELOG.md").read_text()
    head = f"## {version}\n"
    if head not in text:
        raise SystemExit(f"CHANGELOG.md has no section for {version}; write it before releasing")
    body = text.split(head, 1)[1].split("\n## ", 1)[0].strip()
    return (f"abstract-sentinel {version}. The installer checks its manifest against manifest.json.sha256.\n\n{body}\n")


def main(argv):
    asset = bc.RELEASE_DIR / "manifest.json.sha256"
    want = asset.read_text().split()[0]
    url = f"{bc.RAW_HOST}{bc.RAW_PATH}/_cli/abstract-sentinel/manifest.json"
    print(f"release {bc.RELEASE_TAG} on {bc.MIRROR}: asset manifest.json.sha256 = {want}")
    try:
        served = hashlib.sha256(urllib.request.urlopen(url, timeout=30).read()).hexdigest()
    except Exception as e:  # noqa: BLE001
        print(f"the tag's manifest is not served yet ({url}: {e}); publish the mirror with the tag first")
        return 1
    if served != want:
        print(f"the manifest served at the tag ({served}) is not this build's ({want}); nothing published")
        return 1
    cmd = ["gh", "release", "create", bc.RELEASE_TAG, str(asset), "--repo", bc.MIRROR, "--title", bc.RELEASE_TAG,
           "--notes", notes(bc.VERSION)]
    if "--publish" not in argv:
        print("would run: " + " ".join(cmd))
        return 0
    if input(f"Create release {bc.RELEASE_TAG} on {bc.MIRROR}? Type the tag to confirm: ").strip() != bc.RELEASE_TAG:
        print("not published")
        return 1
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
