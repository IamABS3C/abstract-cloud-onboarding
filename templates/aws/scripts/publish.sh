#!/usr/bin/env bash
#
# publish.sh - Validate, (optionally) create the S3 bucket, and upload every
# Abstract Security CloudFormation template so they can be used with the
# "Launch Stack" quick-create buttons and the master nested stack (which
# references its children by https URL).
#
# Usage:
#   scripts/publish.sh --bucket <name> [options]
#
# Options:
#   --bucket <name>     Target S3 bucket (required).
#   --prefix <path>     Key prefix inside the bucket (default: abstract).
#   --region <region>   Region for the bucket / upload (default: $AWS_REGION,
#                       else $AWS_DEFAULT_REGION, else us-east-1).
#   --create-bucket     Create the bucket if it does not exist, with versioning,
#                       Block Public Access, and SSE-S3 enabled.
#   --public-read       Make the uploaded objects readable (templates only) so
#                       the quick-create buttons work without auth. Off by
#                       default; the master stack only needs the deployer's
#                       own read access, not public.
#   --acl-public        Alias for --public-read.
#   --dry-run           Print what would happen; change nothing.
#   --no-validate       Skip cfn-lint validation.
#   -h, --help          Show this help.
#
# Examples:
#   scripts/publish.sh --bucket my-cfn-bucket --create-bucket
#   scripts/publish.sh --bucket my-cfn-bucket --prefix abstract --region us-west-2
#   scripts/publish.sh --bucket my-cfn-bucket --create-bucket --public-read

set -euo pipefail

BUCKET=""
PREFIX="abstract"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
CREATE_BUCKET=false
PUBLIC_READ=false
DRY_RUN=false
VALIDATE=true

die() { echo "ERROR: $*" >&2; exit 1; }
run() { if $DRY_RUN; then echo "+ $*"; else eval "$@"; fi; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bucket)      BUCKET="${2:-}"; shift 2 ;;
    --prefix)      PREFIX="${2:-}"; shift 2 ;;
    --region)      REGION="${2:-}"; shift 2 ;;
    --create-bucket) CREATE_BUCKET=true; shift ;;
    --public-read|--acl-public) PUBLIC_READ=true; shift ;;
    --dry-run)     DRY_RUN=true; shift ;;
    --no-validate) VALIDATE=false; shift ;;
    -h|--help)     sed -n '2,40p' "$0"; exit 0 ;;
    *)             die "Unknown option: $1 (use --help)" ;;
  esac
done

[[ -n "$BUCKET" ]] || die "--bucket is required (use --help)."
command -v aws >/dev/null 2>&1 || die "aws CLI not found."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/../cloudformation" && pwd)"

echo "==> Region : $REGION"
echo "==> Bucket : s3://${BUCKET}/${PREFIX}/"
$DRY_RUN && echo "==> DRY RUN (no changes will be made)"

# --- validate ---------------------------------------------------------------
if $VALIDATE; then
  if command -v cfn-lint >/dev/null 2>&1; then
    echo "==> Validating templates with cfn-lint..."
    cfn-lint "$TEMPLATE_DIR"/*.yaml && echo "    cfn-lint: 0 errors"
  else
    echo "==> cfn-lint not installed; skipping (pip install cfn-lint to enable)."
  fi
fi

# --- create bucket (optional) ----------------------------------------------
bucket_exists() { aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; }

if bucket_exists; then
  echo "==> Bucket already exists; reusing it."
elif $CREATE_BUCKET; then
  echo "==> Creating bucket ${BUCKET} in ${REGION}..."
  if [[ "$REGION" == "us-east-1" ]]; then
    run "aws s3api create-bucket --bucket '$BUCKET' --region '$REGION'"
  else
    run "aws s3api create-bucket --bucket '$BUCKET' --region '$REGION' \
        --create-bucket-configuration LocationConstraint='$REGION'"
  fi
  echo "==> Enabling versioning, encryption, and Block Public Access..."
  run "aws s3api put-bucket-versioning --bucket '$BUCKET' \
      --versioning-configuration Status=Enabled"
  run "aws s3api put-bucket-encryption --bucket '$BUCKET' \
      --server-side-encryption-configuration \
      '{\"Rules\":[{\"ApplyServerSideEncryptionByDefault\":{\"SSEAlgorithm\":\"AES256\"}}]}'"
  if ! $PUBLIC_READ; then
    run "aws s3api put-public-access-block --bucket '$BUCKET' \
        --public-access-block-configuration \
        BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"
  fi
else
  die "Bucket ${BUCKET} not found. Re-run with --create-bucket to create it."
fi

# --- upload -----------------------------------------------------------------
echo "==> Uploading templates..."
EXTRA_ARGS=""
$PUBLIC_READ && EXTRA_ARGS="--acl public-read"
for f in "$TEMPLATE_DIR"/*.yaml; do
  name="$(basename "$f")"
  run "aws s3 cp '$f' 's3://${BUCKET}/${PREFIX}/${name}' \
      --region '$REGION' --content-type 'application/x-yaml' $EXTRA_ARGS"
  echo "    + ${name}"
done

# --- summary ----------------------------------------------------------------
if [[ "$REGION" == "us-east-1" ]]; then
  BASE_URL="https://${BUCKET}.s3.amazonaws.com/${PREFIX}"
else
  BASE_URL="https://${BUCKET}.s3.${REGION}.amazonaws.com/${PREFIX}"
fi

cat <<EOF

==> Done.

TemplateBaseUrl / TEMPLATE_URL:
  ${BASE_URL}

Master nested-stack deploy:
  aws cloudformation deploy \\
    --template-file ${TEMPLATE_DIR}/s3-log-sources-multi.yaml \\
    --stack-name abstract-aws --capabilities CAPABILITY_NAMED_IAM \\
    --region ${REGION} \\
    --parameter-overrides TemplateBaseUrl=${BASE_URL} \\
                          AbstractPrincipalArn=... ExternalId=... \\
                          EnableCloudTrail=true

Quick-create button URL (replace TEMPLATE_URL in the README):
  ${BASE_URL}
EOF

$PUBLIC_READ || cat <<'EOF'

Note: objects uploaded private. Quick-create buttons in the console work for
anyone who can read the object; for a public landing page re-run with
--public-read (and ensure the bucket policy/ownership permits public objects).
EOF
