#!/usr/bin/env bash
# Publish the Launchpad to AWS App Runner as a hosted, EXPORT-ONLY instance.
#
#   aws sso login --profile abs          # tokens expire; do this first
#   AWS_PROFILE=abs bash deploy/apprunner-deploy.sh
#
# What this creates (and bills): one ECR repository, one App Runner service.
# It attaches NO instance role, so the running app has no AWS identity at all —
# that is the point, and it is what makes a public URL acceptable here.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

REGION="${AWS_REGION:-us-east-1}"
REPO="${REPO:-abstract-aws-launchpad}"
SERVICE="${SERVICE:-abstract-aws-launchpad}"
TAG="${TAG:-$(date +%Y%m%d-%H%M%S)}"

ACCT=$(aws sts get-caller-identity --query Account --output text)
ECR="$ACCT.dkr.ecr.$REGION.amazonaws.com/$REPO"

# The access code is the ONLY control in front of this URL. Generated, never baked
# into the image, printed once at the end.
CODE="${LAUNCHPAD_ACCESS_CODE:-$(openssl rand -hex 16)}"

# Who may frame this page. Default stays 'none' (and the app then also sends
# X-Frame-Options: DENY). Widen it only for a surface that genuinely embeds the app —
# a Notion page, say — because framing re-opens clickjacking on a page that issues a
# session token. The access-code gate is what makes that acceptable here.
FRAME_ANCESTORS="${LAUNCHPAD_FRAME_ANCESTORS:-}"
[ -z "$FRAME_ANCESTORS" ] && FRAME_ANCESTORS="'none'"

echo "==> account $ACCT · region $REGION"

# ── 1. ECR ──────────────────────────────────────────────────────────────────
aws ecr describe-repositories --repository-names "$REPO" --region "$REGION" >/dev/null 2>&1 \
  || aws ecr create-repository --repository-name "$REPO" --region "$REGION" \
       --image-scanning-configuration scanOnPush=true >/dev/null
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR%/*}" >/dev/null

# ── 2. image ────────────────────────────────────────────────────────────────
# --platform/--provenance are load-bearing: App Runner pulls linux/amd64 and an
# attestation manifest list from a Mac build fails to pull.
echo "==> building linux/amd64"
docker build --platform linux/amd64 --provenance=false -t "$ECR:$TAG" -t "$ECR:latest" .
docker push -q "$ECR:$TAG" && docker push -q "$ECR:latest"

# ── 3. the ECR access role (build-time pull only; NOT an instance role) ─────
ROLE=AppRunnerECRAccessRole
aws iam get-role --role-name "$ROLE" >/dev/null 2>&1 || aws iam create-role --role-name "$ROLE" \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
    "Principal":{"Service":"build.apprunner.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name "$ROLE" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess >/dev/null 2>&1 || true
ROLE_ARN="arn:aws:iam::$ACCT:role/$ROLE"

# ── 4. service ──────────────────────────────────────────────────────────────
cat > /tmp/apprunner-src.json <<JSON
{ "ImageRepository": {
    "ImageIdentifier": "$ECR:$TAG",
    "ImageRepositoryType": "ECR",
    "ImageConfiguration": {
      "Port": "8321",
      "RuntimeEnvironmentVariables": {
        "LAUNCHPAD_BIND": "0.0.0.0",
        "LAUNCHPAD_PORT": "8321",
        "LAUNCHPAD_LIGHT": "1",
        "LAUNCHPAD_EXPORT_ONLY": "1",
        "LAUNCHPAD_NO_OPEN": "1",
        "LAUNCHPAD_TRUST_FORWARDED_PROTO": "1",
        "LAUNCHPAD_FRAME_ANCESTORS": "$FRAME_ANCESTORS",
        "LAUNCHPAD_ACCESS_CODE": "$CODE"
      } } },
  "AutoDeploymentsEnabled": false,
  "AuthenticationConfiguration": { "AccessRoleArn": "$ROLE_ARN" } }
JSON

if aws apprunner list-services --region "$REGION" \
     --query "ServiceSummaryList[?ServiceName=='$SERVICE'].ServiceArn" --output text | grep -q .; then
  ARN=$(aws apprunner list-services --region "$REGION" \
        --query "ServiceSummaryList[?ServiceName=='$SERVICE'].ServiceArn" --output text)
  echo "==> updating $SERVICE"
  aws apprunner update-service --region "$REGION" --service-arn "$ARN" \
    --source-configuration file:///tmp/apprunner-src.json >/dev/null
else
  echo "==> creating $SERVICE"
  ARN=$(aws apprunner create-service --region "$REGION" --service-name "$SERVICE" \
    --source-configuration file:///tmp/apprunner-src.json \
    --instance-configuration '{"Cpu":"256","Memory":"512"}' \
    --health-check-configuration '{"Protocol":"TCP"}' \
    --query 'Service.ServiceArn' --output text)
fi

echo "==> waiting for RUNNING"
for _ in $(seq 1 60); do
  S=$(aws apprunner describe-service --region "$REGION" --service-arn "$ARN" --query 'Service.Status' --output text)
  [ "$S" = "RUNNING" ] && break
  [ "$S" = "CREATE_FAILED" ] && { echo "CREATE_FAILED — check App Runner logs"; exit 1; }
  sleep 10
done
URL=$(aws apprunner describe-service --region "$REGION" --service-arn "$ARN" --query 'Service.ServiceUrl' --output text)

# ── 5. the Host allowlist, which needs the URL that only exists now ────────
# Deliberately the EXACT host, never ".awsapprunner.com" — that suffix would match
# every App Runner service in AWS.
python3 - "$URL" /tmp/apprunner-src.json <<'PY'
import json, sys
host, path = sys.argv[1], sys.argv[2]
d = json.load(open(path))
d["ImageRepository"]["ImageConfiguration"]["RuntimeEnvironmentVariables"]["LAUNCHPAD_ALLOWED_HOSTS"] = host
json.dump(d, open(path, "w"))
PY
aws apprunner update-service --region "$REGION" --service-arn "$ARN" \
  --source-configuration file:///tmp/apprunner-src.json >/dev/null
rm -f /tmp/apprunner-src.json

echo
echo "  URL:         https://$URL/"
echo "  Access code: $CODE"
echo "  Export-only: no instance role, no AWS identity, deploy routes refused."
