#!/usr/bin/env bash
# Decide whether an AWS account lets the Launch Stack bucket be public, before anything is deployed.
#
#   scripts/public-bucket-preflight.sh <account-id>
#
# Reads the account-level S3 Block Public Access settings. Prints them and exits 0 only when both
# BlockPublicPolicy and RestrictPublicBuckets are False (either one stops anonymous reads through
# the bucket's public policy), or when the account has no Block Public Access configuration at all
# (NoSuchPublicAccessBlockConfiguration, which blocks nothing). Anything else exits 1 with the
# reason: BlockPublicPolicy True, and also any failure to read the setting (access denied, an
# expired session, unexpected output). release.sh used to read a failed lookup as "allowed", so a
# blocked account was only caught by the end-to-end check, after the deploy had changed the site.
# Kept apart from release.sh so the decision is tested with a stub aws, without AWS.
set -uo pipefail

[ $# -eq 1 ] && [ -n "$1" ] || { echo "usage: public-bucket-preflight.sh <account-id>" >&2; exit 2; }
acct="$1"

errf="$(mktemp)"; trap 'rm -f "$errf"' EXIT
# stdout and stderr apart: a CLI warning on stderr must not turn a clean "False" into a stop.
res="$(aws s3control get-public-access-block --account-id "$acct" \
         --query '[PublicAccessBlockConfiguration.BlockPublicPolicy, PublicAccessBlockConfiguration.RestrictPublicBuckets]' \
         --output text 2>"$errf")"
rc=$?
err="$(cat "$errf")"
if [ "$rc" -eq 0 ]; then
  case "$(printf '%s' "$res" | tr -s ' \t\n' ' ' | sed 's/ $//')" in
    "False False") echo "account-level BlockPublicPolicy: False, RestrictPublicBuckets: False"; exit 0 ;;
    "True "*) echo "account $acct blocks public bucket policies (S3 Block Public Access, account level, BlockPublicPolicy); the Launch Stack bucket cannot serve templates"; exit 1 ;;
    "False True") echo "account $acct restricts public buckets (S3 Block Public Access, account level, RestrictPublicBuckets); anonymous Launch Stack downloads would be refused"; exit 1 ;;
    *) echo "could not tell whether account $acct allows a public bucket: the lookup returned '${res}'"; exit 1 ;;
  esac
fi
case "$res $err" in
  *NoSuchPublicAccessBlockConfiguration*) echo "account-level Block Public Access: not configured (nothing blocked)"; exit 0 ;;
esac
echo "could not read account $acct's S3 Block Public Access setting, so the release cannot prove the Launch Stack bucket may be public: $(printf '%s %s' "$res" "$err" | tr '\n' ' ')"
exit 1
