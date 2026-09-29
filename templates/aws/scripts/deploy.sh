#!/usr/bin/env bash
#
# deploy.sh - Guided deploy of an Abstract Security source. Lets you choose the
# region and source, and (in interactive mode) pick existing buckets / queues /
# KMS keys / streams / log groups from a live menu instead of typing ARNs.
#
# Usage (interactive):
#   scripts/deploy.sh
#
# Usage (non-interactive):
#   scripts/deploy.sh \
#     --source CloudTrail --region us-east-1 \
#     --stack-name abstract-cloudtrail \
#     --principal <arn-or-account> --external-id <id> \
#     [--auth AssumeRole|AccessKey] [--bucket-mode CreateNew|UseExisting] \
#     [--bucket <name>] [--queue-mode CreateNew|UseExisting] [--queue-arn <arn>] \
#     [--queue-url <url>] [--bucket-enc SSE-S3|SSE-KMS] [--queue-enc SSE-SQS|SSE-KMS] \
#     [--kms-mode None|CreateNew|UseExisting] [--kms-arn <arn>] \
#     [--export-ssm] [--extra Key=Value ...] [--dry-run]
#
# SOURCE is one of: CloudTrail CloudFront LoadBalancer Route53Resolver
#                   S3AccessLogs VPCFlowLogs WAF GenericS3
#                   CloudWatchLogs Kinesis SecurityLake

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/../cloudformation" && pwd)"

SOURCE=""; REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-}}"; STACK_NAME=""
PRINCIPAL=""; EXTERNAL_ID=""; AUTH="AssumeRole"
BUCKET_MODE="CreateNew"; BUCKET=""; QUEUE_MODE="CreateNew"; QUEUE_ARN=""; QUEUE_URL=""
BUCKET_ENC="SSE-S3"; QUEUE_ENC="SSE-SQS"; KMS_MODE="None"; KMS_ARN=""
EXPORT_SSM=false; DRY_RUN=false; PROFILE_ARG=""
EXTRA_PARAMS=()

die() { echo "ERROR: $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source) SOURCE="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --stack-name) STACK_NAME="$2"; shift 2 ;;
    --principal) PRINCIPAL="$2"; shift 2 ;;
    --external-id) EXTERNAL_ID="$2"; shift 2 ;;
    --auth) AUTH="$2"; shift 2 ;;
    --bucket-mode) BUCKET_MODE="$2"; shift 2 ;;
    --bucket) BUCKET="$2"; shift 2 ;;
    --queue-mode) QUEUE_MODE="$2"; shift 2 ;;
    --queue-arn) QUEUE_ARN="$2"; shift 2 ;;
    --queue-url) QUEUE_URL="$2"; shift 2 ;;
    --bucket-enc) BUCKET_ENC="$2"; shift 2 ;;
    --queue-enc) QUEUE_ENC="$2"; shift 2 ;;
    --kms-mode) KMS_MODE="$2"; shift 2 ;;
    --kms-arn) KMS_ARN="$2"; shift 2 ;;
    --export-ssm) EXPORT_SSM=true; shift ;;
    --profile) PROFILE_ARG="--profile $2"; shift 2 ;;
    --extra) EXTRA_PARAMS+=("$2"); shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) die "Unknown option: $1" ;;
  esac
done

command -v aws >/dev/null 2>&1 || die "aws CLI not found."

# shellcheck disable=SC2086
awsq() { aws $PROFILE_ARG --region "$REGION" "$@" 2>/dev/null || true; }

# Pick one value from a newline list via a numbered menu (interactive only).
choose() {
  local prompt="$1"; shift
  local items=("$@")
  [[ ${#items[@]} -eq 0 ]] && { echo ""; return; }
  echo "$prompt" >&2
  local i=1
  for it in "${items[@]}"; do echo "  [$i] $it" >&2; i=$((i+1)); done
  echo "  [0] (enter manually / skip)" >&2
  local pick; read -r -p "Choice: " pick
  [[ "$pick" =~ ^[0-9]+$ ]] || { echo ""; return; }
  [[ "$pick" -eq 0 ]] && { read -r -p "Value: " manual; echo "$manual"; return; }
  echo "${items[$((pick-1))]}"
}

interactive() {
  command -v aws >/dev/null || die "aws required for interactive mode."
  if [[ -z "$REGION" ]]; then read -r -p "Region (e.g. us-east-1): " REGION; fi
  echo "Sources: CloudTrail CloudFront LoadBalancer Route53Resolver S3AccessLogs VPCFlowLogs WAF GenericS3 CloudWatchLogs Kinesis SecurityLake"
  read -r -p "Source: " SOURCE
  [[ -z "$STACK_NAME" ]] && read -r -p "Stack name: " STACK_NAME
  read -r -p "Auth mode [AssumeRole/AccessKey] (AssumeRole): " a; AUTH="${a:-AssumeRole}"
  read -r -p "Abstract principal ARN or account id: " PRINCIPAL
  read -r -s -p "External ID: " EXTERNAL_ID; echo

  case "$SOURCE" in
    CloudWatchLogs|Kinesis|SecurityLake) ;;
    *)
      read -r -p "Bucket mode [CreateNew/UseExisting] (CreateNew): " bm; BUCKET_MODE="${bm:-CreateNew}"
      if [[ "$BUCKET_MODE" == "UseExisting" ]]; then
        mapfile -t bks < <(awsq s3api list-buckets --query 'Buckets[].Name' --output text | tr '\t' '\n')
        BUCKET="$(choose "Existing buckets:" "${bks[@]}")"
      fi
      read -r -p "Queue mode [CreateNew/UseExisting] (CreateNew): " qm; QUEUE_MODE="${qm:-CreateNew}"
      if [[ "$QUEUE_MODE" == "UseExisting" ]]; then
        mapfile -t qs < <(awsq sqs list-queues --query 'QueueUrls' --output text | tr '\t' '\n')
        QUEUE_URL="$(choose "Existing queues:" "${qs[@]}")"
        [[ -n "$QUEUE_URL" ]] && QUEUE_ARN="$(awsq sqs get-queue-attributes --queue-url "$QUEUE_URL" --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)"
      fi
      read -r -p "Bucket encryption [SSE-S3/SSE-KMS] (SSE-S3): " be; BUCKET_ENC="${be:-SSE-S3}"
      ;;
  esac

  if [[ "$BUCKET_ENC" == "SSE-KMS" || "$QUEUE_ENC" == "SSE-KMS" ]]; then
    read -r -p "KMS mode [None/CreateNew/UseExisting] (CreateNew): " km; KMS_MODE="${km:-CreateNew}"
    if [[ "$KMS_MODE" == "UseExisting" ]]; then
      mapfile -t aliases < <(awsq kms list-aliases --query "Aliases[?starts_with(AliasName,'alias/aws/')==\`false\`].TargetKeyId" --output text | tr '\t' '\n')
      key_id="$(choose "Existing KMS keys:" "${aliases[@]}")"
      [[ -n "$key_id" ]] && KMS_ARN="$(awsq kms describe-key --key-id "$key_id" --query 'KeyMetadata.Arn' --output text)"
    fi
  fi
  read -r -p "Export outputs to SSM Parameter Store? [y/N]: " es; [[ "$es" =~ ^[Yy]$ ]] && EXPORT_SSM=true
}

# Enter interactive mode when no source was supplied.
[[ -z "$SOURCE" ]] && interactive

[[ -n "$SOURCE" ]]     || die "Source is required."
[[ -n "$REGION" ]]     || die "Region is required."
[[ -n "$STACK_NAME" ]] || STACK_NAME="abstract-$(echo "$SOURCE" | tr '[:upper:]' '[:lower:]')"

# Map source -> template + parameter set.
PARAMS=()
case "$SOURCE" in
  CloudWatchLogs)
    TEMPLATE="$TEMPLATE_DIR/abstract-aws-cloudwatch-logs.yaml"
    PARAMS=(AuthMode="$AUTH" AbstractPrincipalArn="$PRINCIPAL" ExternalId="$EXTERNAL_ID") ;;
  Kinesis)
    TEMPLATE="$TEMPLATE_DIR/abstract-aws-kinesis.yaml"
    PARAMS=(AuthMode="$AUTH" AbstractPrincipalArn="$PRINCIPAL" ExternalId="$EXTERNAL_ID") ;;
  SecurityLake)
    TEMPLATE="$TEMPLATE_DIR/abstract-aws-waf-security-lake.yaml"
    PARAMS=(AbstractAccountId="$PRINCIPAL" ExternalId="$EXTERNAL_ID") ;;
  CloudTrail|CloudFront|LoadBalancer|Route53Resolver|S3AccessLogs|VPCFlowLogs|WAF|GenericS3)
    TEMPLATE="$TEMPLATE_DIR/abstract-aws-s3sqs.yaml"
    PARAMS=(SourceType="$SOURCE" AuthMode="$AUTH" AbstractPrincipalArn="$PRINCIPAL" ExternalId="$EXTERNAL_ID"
            BucketMode="$BUCKET_MODE" QueueMode="$QUEUE_MODE"
            BucketEncryption="$BUCKET_ENC" QueueEncryption="$QUEUE_ENC" KmsMode="$KMS_MODE")
    [[ "$SOURCE" == "CloudTrail" ]] && PARAMS+=(NotificationPath=CloudTrailToSNSToSQS)
    [[ -n "$BUCKET" ]]    && PARAMS+=(BucketName="$BUCKET")
    [[ -n "$QUEUE_ARN" ]] && PARAMS+=(ExistingQueueArn="$QUEUE_ARN")
    [[ -n "$QUEUE_URL" ]] && PARAMS+=(ExistingQueueUrl="$QUEUE_URL")
    [[ -n "$KMS_ARN" ]]   && PARAMS+=(ExistingKmsKeyArn="$KMS_ARN")
    ;;
  *) die "Unknown source: $SOURCE" ;;
esac

# SecurityLake template has no ExportToSsm parameter; all others do.
if $EXPORT_SSM && [[ "$SOURCE" != "SecurityLake" ]]; then PARAMS+=(ExportToSsm=true); fi
[[ ${#EXTRA_PARAMS[@]} -gt 0 ]] && PARAMS+=("${EXTRA_PARAMS[@]}")

CMD=(aws cloudformation deploy
     --template-file "$TEMPLATE"
     --stack-name "$STACK_NAME"
     --region "$REGION"
     --capabilities CAPABILITY_NAMED_IAM
     --parameter-overrides "${PARAMS[@]}")
[[ -n "$PROFILE_ARG" ]] && CMD+=($PROFILE_ARG)

echo "==> Deploy command:"
printf '   %q ' "${CMD[@]}"; echo

if $DRY_RUN; then echo "(dry run; not executing)"; exit 0; fi
"${CMD[@]}"

echo
echo "==> Outputs:"
aws $PROFILE_ARG cloudformation describe-stacks --region "$REGION" \
  --stack-name "$STACK_NAME" --query 'Stacks[0].Outputs' --output table
