"""Is a version of abstract-sentinel really released? The public one-line start reads install.sh from the destinations
repository's main branch; that file names one version, and installs the files of that version's tag after checking the
tag's manifest against manifest.json.sha256, an asset of the tag's GitHub release. A version whose tag or release is
missing makes the one-line start fail for every customer (1.1.0's files were published without either: a 404 until
they were made by hand). scripts/publish-destinations.sh runs this before and after it moves main.

  python tools/sentinel-solution/cli/release_check.py state             this build's version: released | tagged | new | changed
  python tools/sentinel-solution/cli/release_check.py check VERSION     exit 1 unless the tag, the asset and the manifest agree
  python tools/sentinel-solution/cli/release_check.py published [--wait S]
                                                                        the version main's install.sh names, then check it

Every failure names the next command. ABSTRACT_RELEASE_RAW_BASE and ABSTRACT_RELEASE_DOWNLOAD_BASE replace
https://raw.githubusercontent.com and https://github.com (a local server in the tests). Reads only.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_cli as bc  # noqa: E402

RELEASE_CMD = "python tools/sentinel-solution/cli/release_cli.py --publish"
BUMP = "bump tools/sentinel-solution/cli/src/VERSION, add its section to tools/sentinel-solution/cli/CHANGELOG.md, rebuild and publish again"


def raw_base() -> str:
    return os.environ.get("ABSTRACT_RELEASE_RAW_BASE", bc.RAW_HOST).rstrip("/")


def download_base() -> str:
    return os.environ.get("ABSTRACT_RELEASE_DOWNLOAD_BASE", "https://github.com").rstrip("/")


def tag_of(version: str) -> str:
    return f"abstract-sentinel-v{version}"


def manifest_url(ref: str) -> str:
    return f"{raw_base()}/{bc.MIRROR}/{ref}/{bc.RAW_SUBPATH}/_cli/abstract-sentinel/manifest.json"


def install_sh_url(ref: str = "main") -> str:
    return f"{raw_base()}/{bc.MIRROR}/{ref}/{bc.RAW_SUBPATH}/_cli/abstract-sentinel/install.sh"


def asset_url(version: str) -> str:
    return f"{download_base()}/{bc.MIRROR}/releases/download/{tag_of(version)}/manifest.json.sha256"


def fetch(url: str) -> bytes | None:
    """The body, or None on 404 (or any HTTP error: a file that is not served)."""
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError:
        return None


def version_of_install_sh(text: str) -> str:
    m = re.search(r'RAW_PATH="[^"]*/abstract-sentinel-v([0-9][0-9A-Za-z.\-]*)/', text)
    if not m:
        raise ValueError("install.sh names no abstract-sentinel-v<version> tag")
    return m.group(1)


def check(version: str) -> list[str]:
    """What is wrong with the release of VERSION, each with the next command; [] when the tag, asset and manifest agree."""
    tag = tag_of(version)
    man = fetch(manifest_url(tag))
    if man is None:
        return [f"the tag {tag} serves no manifest ({manifest_url(tag)}): the tag is missing. Next: push the tag from the "
                f"publish clone (bash scripts/publish-destinations.sh --push makes it), then {RELEASE_CMD}"]
    asset = fetch(asset_url(version))
    if asset is None:
        return [f"the release {tag} has no asset manifest.json.sha256 ({asset_url(version)}). Next: {RELEASE_CMD}"]
    want = asset.decode("utf-8", "replace").split()[0].lower() if asset.split() else ""
    got = hashlib.sha256(man).hexdigest()
    if want != got:
        return [f"the release asset of {tag} ({want[:12]}) does not match the manifest served at the tag ({got[:12]}): a published "
                f"version was changed or its asset is stale. Do not move a published version: {BUMP}"]
    if f'"version": "{version}"' not in man.decode("utf-8", "replace"):
        return [f"the manifest at {tag} is not version {version}. Next: {BUMP}"]
    return []


def state() -> str:
    """This build's version against the public repository: released (tag, asset and this build agree), tagged (the tag
    serves this build, no release yet), new (no tag), changed (the tag serves other files: the version must be bumped)."""
    built = (bc.OUT / "manifest.json").read_bytes()
    man = fetch(manifest_url(bc.RELEASE_TAG))
    if man is None:
        return "new"
    if hashlib.sha256(man).hexdigest() != hashlib.sha256(built).hexdigest():
        return "changed"
    return "released" if not check(bc.VERSION) else "tagged"


def published(wait: int = 0) -> tuple[str, list[str]]:
    """The version main's install.sh names, and what is wrong with its release. Waits up to WAIT seconds for GitHub's raw
    cache (about five minutes after a push) to serve the new install.sh, when this build's version is not served yet."""
    deadline = time.time() + wait
    while True:
        body = fetch(install_sh_url("main"))
        if body is None:
            return "", [f"main serves no install.sh ({install_sh_url('main')}). Next: bash scripts/publish-destinations.sh --push"]
        v = version_of_install_sh(body.decode("utf-8", "replace"))
        if v == bc.VERSION or time.time() >= deadline:
            break
        time.sleep(20)
    return v, check(v)


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("state", "check", "published"):
        print(__doc__)
        return 2
    if argv[0] == "state":
        s = state()
        print(s)
        if s == "changed":
            print(f"  RELEASE STOPPED: the tag {bc.RELEASE_TAG} already serves other installer files than this build. {BUMP}.", file=sys.stderr)
            return 1
        return 0
    if argv[0] == "check":
        v, problems = argv[1], check(argv[1])
    else:
        wait = int(argv[argv.index("--wait") + 1]) if "--wait" in argv else 0
        v, problems = published(wait)
    if problems:
        print("\n".join(f"\n  RELEASE CHECK FAILED for abstract-sentinel {v or '?'}: {p}\n" for p in problems), file=sys.stderr)
        return 1
    print(f"abstract-sentinel {v}: tag {tag_of(v)}, its release asset and its manifest agree")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
