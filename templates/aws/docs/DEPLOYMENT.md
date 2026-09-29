# Deployment guide

Step-by-step for every deployment method, plus region/resource selection, StackSets, and
troubleshooting.

## Prerequisites

- AWS CLI v2, authenticated (`aws sts get-caller-identity` works).
- Permission to create IAM roles/users, S3, SQS, SNS, KMS, and the producer resources.
- (Optional) `cfn-lint` for local validation: `pip install cfn-lint`.
- From Abstract: the **principal ARN/account ID** and the **External ID** for the source.

---

## Method 1 — Guided script (recommended first run)

```bash
scripts/deploy.sh
```

You'll be prompted for region, source, auth, and (for S3+SQS sources) whether to create or
reuse the bucket/queue — existing resources are offered as numbered menus. Non-interactive:

```bash
scripts/deploy.sh \
  --source CloudTrail --region us-east-1 --stack-name abstract-cloudtrail \
  --principal 111122223333 --external-id SECRET --auth AssumeRole --export-ssm
```

---

## Method 2 — Direct CLI

```bash
aws cloudformation deploy \
  --template-file templates/s3-log-source.yaml \
  --stack-name abstract-vpcflow --region us-east-1 \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
      SourceType=VPCFlowLogs AuthMode=AssumeRole \
      AbstractPrincipalArn=111122223333 ExternalId=SECRET \
      VpcFlowResourceId=vpc-0abc123 VpcFlowTrafficType=ALL \
      BucketEncryption=SSE-KMS QueueEncryption=SSE-KMS KmsMode=CreateNew \
      ExportToSsm=true
```

Read outputs:

```bash
aws cloudformation describe-stacks --stack-name abstract-vpcflow \
  --query 'Stacks[0].Outputs' --output table
```

---

## Method 3 — Console (Launch Stack)

1. Publish the templates (Method 5 below) and copy the printed base URL.
2. Open the README's Launch button (or paste the quick-create URL with `TEMPLATE_URL`
   replaced).
3. The console shows grouped, labeled parameters; enumerated ones are dropdowns. Fill the
   identity fields, choose modes, and deploy.

---

## Method 4 — Master nested stack (many sources at once)

```bash
scripts/publish.sh --bucket my-cfn-bucket --create-bucket --region us-east-1

aws cloudformation deploy \
  --template-file templates/s3-log-sources-multi.yaml \
  --stack-name abstract-aws --region us-east-1 --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
      TemplateBaseUrl=https://my-cfn-bucket.s3.amazonaws.com/abstract \
      AuthMode=AssumeRole AbstractPrincipalArn=111122223333 ExternalId=SECRET \
      BucketEncryption=SSE-KMS KmsMode=CreateNew ExportToSsm=true \
      EnableCloudTrail=true EnableVPCFlowLogs=true EnableWAF=true \
      VpcFlowResourceId=vpc-0abc123 \
      WafWebAclArn=arn:aws:wafv2:us-east-1:111122223333:regional/webacl/x/abc
```

Shared identity/encryption/`ExportToSsm` flow down to every enabled child.

---

## Method 5 — Publish templates for hosting

```bash
scripts/publish.sh --bucket my-cfn-bucket --create-bucket           # create + upload
scripts/publish.sh --bucket my-cfn-bucket --region us-west-2        # existing bucket
scripts/publish.sh --bucket my-cfn-bucket --public-read             # shareable buttons
scripts/publish.sh --bucket my-cfn-bucket --create-bucket --dry-run # preview
```

---

## Choosing the region

CloudFormation deploys to **one region per stack**. Set it with `--region` (scripts & CLI),
`AWS_REGION`, or the console region selector. To cover multiple regions, repeat the deploy or
use StackSets (below). Templates contain no hard-coded region — every ARN derives from
`${AWS::Region}`/`${AWS::Partition}`.

## Resource selection (existing vs. new)

```bash
# 1) Discover what already exists
scripts/discover.sh --region us-east-1 buckets queues keys
scripts/discover.sh --all-regions streams loggroups

# 2) Reference it
... BucketMode=UseExisting BucketName=my-existing-logs \
    QueueMode=UseExisting ExistingQueueArn=arn:aws:sqs:... ExistingQueueUrl=https://sqs... \
    KmsMode=UseExisting ExistingKmsKeyArn=arn:aws:kms:...
```

**Why no native dropdown for buckets/keys/queues/streams/log groups?** CloudFormation only
offers live dropdowns for SSM parameters and a fixed set of EC2-class types. Forcing an
AWS-specific type would make the parameter *mandatory and non-blank*, which breaks the
universal multi-source template (most of those params are only relevant for one source). So
the repo provides `discover.sh` (list) + `deploy.sh` (interactive menus) instead, and
`ExportToSsm` so a stack's outputs become SSM-referenceable. A future **Lambda-backed lookup
macro** (see [ROADMAP.md](ROADMAP.md)) can add true in-console live dropdowns; it's opt-in
because it adds a Lambda + permissions and complicates quick-create.

## Looking up / resolving / wiring with the helper

Deploy [`s3-log-sources-helper.yaml`](../cloudformation/s3-log-sources-helper.yaml) to resolve a name to an ARN
or validate a resource at deploy time, and read the result from the outputs:

```bash
# Resolve a KMS alias -> key ARN
aws cloudformation deploy --template-file templates/s3-log-sources-helper.yaml \
  --stack-name abstract-helper-kms --capabilities CAPABILITY_IAM \
  --parameter-overrides Operation=ResolveKmsKey KmsAlias=alias/my-logs-key
aws cloudformation describe-stacks --stack-name abstract-helper-kms \
  --query 'Stacks[0].Outputs' --output table        # -> KmsKeyArn

# Validate a bucket exists; resolve a queue name -> URL+ARN; resolve a WebACL -> ARN
... Operation=ValidateBucket BucketName=my-logs
... Operation=ResolveQueue   QueueName=my-queue
... Operation=ResolveWebAcl  WebAclName=my-acl WebAclScope=REGIONAL

# Wire a producer (write): enable ALB access logs / S3 source-bucket logging
... Operation=EnableAlbAccessLogs LoadBalancerArn=arn:aws:elasticloadbalancing:... \
    TargetBucketName=my-alb-logs TargetPrefix=alb/
... Operation=EnableS3SourceLogging SourceBucketName=app-bucket \
    TargetBucketName=my-access-logs TargetPrefix=app/
```

Deploy it once with `Operation=None` to keep the reusable function and reference its exported
`ServiceToken` from other stacks as a `Custom::AbstractHelper` resource.

## Multi-region / multi-account with StackSets

Use the helper script for the common case:

```bash
scripts/stackset.sh --name abstract-cloudtrail --template templates/s3-log-source.yaml \
  --ou ou-xxxx-xxxxxxxx --regions "us-east-1 us-west-2 eu-west-1" --auto-deploy \
  --param SourceType=CloudTrail --param AbstractPrincipalArn=111122223333 --param ExternalId=SECRET
```

Or by hand:

```bash
aws cloudformation create-stack-set \
  --stack-set-name abstract-cloudtrail \
  --template-body file://templates/s3-log-source.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameters ParameterKey=SourceType,ParameterValue=CloudTrail \
               ParameterKey=AbstractPrincipalArn,ParameterValue=111122223333 \
               ParameterKey=ExternalId,ParameterValue=SECRET \
  --permission-model SERVICE_MANAGED \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false

aws cloudformation create-stack-instances \
  --stack-set-name abstract-cloudtrail \
  --deployment-targets OrganizationalUnitIds=ou-xxxx-xxxxxxxx \
  --regions us-east-1 us-west-2 eu-west-1
```

For org-wide CloudTrail prefer a single **organization trail** (`CtIsOrganizationTrail=true`
+ `CtOrganizationId=o-xxxx`) in the management account over per-account trails.

---

## Updating & deleting

```bash
# Update = re-run deploy with changed parameters (creates a change set automatically)
aws cloudformation deploy --template-file templates/s3-log-source.yaml \
  --stack-name abstract-cloudtrail --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides ... CtIncludeS3DataEvents=true

# Delete (the log bucket is RETAINED by design; empty + remove it manually if desired)
aws cloudformation delete-stack --stack-name abstract-cloudtrail
```

---

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `Requires capabilities: [CAPABILITY_NAMED_IAM]` | Add `--capabilities CAPABILITY_NAMED_IAM`. |
| Bucket policy `CREATE_FAILED` | Check `SourceArnCondition`/`RestrictBySourceAccount`; WAF buckets must start with `aws-waf-logs-`. |
| CloudTrail fails creating with SNS | Use `NotificationPath=CloudTrailToSNSToSQS`. |
| `Multi-Region trail must include global service events` | The template forces `IncludeGlobalServiceEvents=true` for multi-region trails and a Rule blocks the invalid combo — pull the latest template if you hit this. To run a single-region trail with global events off, set `CtIsMultiRegion=false CtIncludeGlobalServiceEvents=false`. |
| `Insights` not generating / rejected | Insights need management events: set `CtIncludeManagementEvents=true` (a Rule enforces this). |
| Org trail fails | Run in the management/delegated account, enable trusted access, set `CtOrganizationId`. |
| No SQS messages | Existing bucket can't be wired by the stack — configure notifications yourself or use `CreateNew`; inspect the DLQ. |
| Abstract read errors | Verify `RoleArn`/`ExternalId`; for `SSE-KMS`, confirm the key grant and that Abstract's role has `kms:Decrypt`. |
| Quick-create 404 | Republish; ensure `TEMPLATE_URL` is replaced and objects are readable. |
| `nested stack` `TemplateURL` invalid | `TemplateBaseUrl` must be an https S3 URL with no trailing slash and the children uploaded. |

Validate locally any time:

```bash
cfn-lint templates/*.yaml      # expect 0 errors
```
