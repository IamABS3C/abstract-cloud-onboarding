"""The lab key scan must refuse to report clean when a key it should look for could not be loaded (round 6)."""
import os, subprocess, sys
from pathlib import Path

SCAN = Path(__file__).resolve().parent / "lab" / "r6" / "keyscan.py"


def test_a_key_that_cannot_be_loaded_fails_the_scan(tmp_path):
    (tmp_path / "a.txt").write_text("nothing secret here\n")
    env = dict(os.environ, KEYSCAN_ACCOUNTS="profile:no-such-account-for-this-test")
    r = subprocess.run([sys.executable, str(SCAN), str(tmp_path)], capture_output=True, text=True, env=env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "could not load" in r.stdout + r.stderr
