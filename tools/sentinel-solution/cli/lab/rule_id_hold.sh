#!/usr/bin/env bash
# Round 6: how long Sentinel holds an analytics rule id after a delete. The Finding rule (39247486-...) was deleted by
# content remove at 2026-12-06T02:56:21Z (run log). This retries `deploy --items rule-finding --yes` through the tool every
# 5 minutes, up to 2 hours, and records each attempt's time and result; the first success is the measured hold.
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"
OUT="$REPO/tools/sentinel-solution/lab/evidence/581-r6-cli-acme2-rule-id-hold.txt"
echo "# Sentinel rule id hold after delete; deleted 2026-12-06T02:56:21Z; earlier refusals 03:15Z (evidence 579) and 03:20:51Z (580)" >> "$OUT"
for i in $(seq 1 24); do
  t="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  bash "$HERE/run_r6.sh" cli acme2 582 a2-finding-once > /dev/null 2>&1
  F="$REPO/tools/sentinel-solution/lab/evidence/582-r6-cli-acme2-acme2-finding-once.txt"
  rc="$(grep '^# exit code' "$F" | tail -1 | awk '{print $4}')"
  why="$(grep -o 'was recently deleted' "$F" | tail -1)"
  echo "attempt $i at $t: exit $rc ${why:+(refused: $why)}" >> "$OUT"
  [ "$rc" = "0" ] && { echo "first success at $t" >> "$OUT"; exit 0; }
  sleep 300
done
echo "no success within 2 hours" >> "$OUT"
