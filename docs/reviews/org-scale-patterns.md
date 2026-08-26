# Org-Scale Cloud Log Onboarding Patterns

status: COMPLETE — researched 2026-08-25 against live vendor documentation

Research question: *"Can you deploy to all our accounts at once, and will accounts we create later be included automatically?"*

Per cloud, this document answers:
(a) mechanism that makes future accounts automatic; (b) exact CLI flag / IaC argument;
(c) remediation for accounts that already exist; (d) what happens on config deletion;
(e) failure mode when the org-scale identity lacks permission (loud vs silent + error signature);
(f) hard limits and quotas.

---

## AWS

There are three distinct org-scale paths, and they answer the customer question differently.
Path 1 (**StackSets**) deploys *your* resources into every account. Path 2 (**organization
trail**) makes one AWS service produce logs for every account without deploying anything
into them. Path 3 (**Security Lake**) is a managed lake that does both and takes the
pipeline away from you.

### A1. StackSets with SERVICE_MANAGED permissions + auto-deployment

**(a) Mechanism.** Automatic deployment is a StackSet-level setting. Per AWS:
"CloudFormation can automatically deploy additional stacks to new AWS Organizations accounts
when they're added to your target organization or organizational units (OUs)." Triggers are
"accounts are added to a target organization or OU, removed from a target organization or OU,
or moved between target OUs."
Source: https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-manage-auto-deployment.html

**Yes — an OU that gains an account later is covered with nothing re-run.** This is the
single most important sentence in the AWS answer. It also applies to *child* OUs of the
target OU. Two documented traps:

- **Parameter overrides do not follow.** "Overridden parameter values only apply to the
  accounts that are currently in the target OUs and their child OUs. Accounts added to the
  target OUs and their child OUs in the future will use the StackSet default values and not
  the overridden values." → design the template so the **defaults are correct**; never rely
  on per-account overrides for a fleet that grows.
- **Account-level filters are ignored by auto-deployment.** "Automatic deployments do not
  consider account level targeting filters. If you target specific accounts and enable
  automatic deployments, your StackSet will continue to deploy to any newly added accounts
  within the deployed organization." → `--deployment-targets AccountFilterType=INTERSECTION`
  is *not* a safety net once auto-deployment is on. This is a real blast-radius surprise.

**(b) Exact flag.**
```
aws cloudformation update-stack-set --stack-set-name my-stackset \
  --use-previous-template \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false
```
(same doc; AWS's own example shows `RetainStacksOnAccountRemoval=true` and an optional
`DependsOn=ARN1,ARN2` — **`false` is set here deliberately to match the recommendation in (d)
below**; flip it only if you would rather keep collecting from a departed account than lose
evidence). `Enabled=false` disables. In CloudFormation IaC the equivalent is
`AWS::CloudFormation::StackSet` → `AutoDeployment: {Enabled, RetainStacksOnAccountRemoval}`;
in Terraform, `aws_cloudformation_stack_set` → `auto_deployment { enabled, retain_stacks_on_account_removal }`.
AWS also recommends enabling **managed execution** with auto-deployment: it "will allow
auto-deployment operations in multiple target accounts to execute concurrently within a
StackSet, increasing processing velocity, especially for larger Organizations."

**Prerequisites (must be done first).** From
https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-enable-trusted-access.html :
1. **Enable all features** in Organizations — "With only consolidated billing features
   enabled, you can't create a StackSet with service-managed permissions."
2. **Activate trusted access** (console banner, or the `ActivateOrganizationsAccess` API).
   This creates `AWSServiceRoleForCloudFormationStackSetsOrgAdmin` in the management account
   and `AWSServiceRoleForCloudFormationStackSetsOrgMember` + a `stacksets-exec-*` role in
   each target account. Must be run by an administrator of the **management account**.
3. Optionally register a **delegated administrator** so the security team can run StackSets
   without the management account. Trusted access cannot be deactivated until all delegated
   administrators are deregistered.

**(c) Existing accounts.** Covered on the first `create-stack-instances`
`--deployment-targets OrganizationalUnitIds=ou-xxxx` call — auto-deployment is only about
the *future*. There is no "backfill" concept because the initial deployment is the backfill.

**(d) Deletion semantics.** Two separate things:
- **Account leaves the target OU/org** → governed by `RetainStacksOnAccountRemoval`.
  `false` = CloudFormation deletes the stack and its resources from that account.
  `true` = "Retained resources stay in their current state, but will no longer be part of
  the StackSet" — i.e. an orphaned, now-unmanaged bucket/role/notification config. For log
  onboarding, `RetainStacksOnAccountRemoval=false` is the clean choice; `true` is the choice
  if you would rather keep collecting than lose evidence, at the cost of drift.
- **Someone deletes the deployed resource inside a member account** → StackSets does **not**
  self-heal. Drift is *detected* (`DriftStatus`) but not corrected; you must run an update.
  Self-healing requires a separate control (an AWS Config rule with remediation, or a
  scheduled StackSet update). Treat "self-heals deletion" as **No** for StackSets.

**(e) Missing-permission failure mode: LOUD, but only if you look at the right field.**
The stack-set operation can report `"Status": "SUCCEEDED"` while individual instances
failed, because success is judged against the failure tolerance:
"if the failure tolerance count is 9, then max concurrency count can't be more than 10.
This will cause the operation to return `SUCCEEDED` even if some stack instances fail."
The real signal is `StatusDetails.FailedStackInstancesCount`. Exact documented signature:
```
"Status": "FAILED",
"StatusReason": "Account 123456789012 should have 'AWSCloudFormationStackSetExecutionRole'
                 role with trust relationship to Role 'AWSCloudFormationStackSetAdministrationRole'.",
"AccountGateResult": {"Status": "SKIPPED", ...}
```
and the instance goes to `"Status": "OUTDATED"` with `StackInstanceStatus.DetailedStatus = FAILED`.
Sources: https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-troubleshooting.html
Detection command: `aws cloudformation list-stack-set-operation-results --filters Name=OPERATION_RESULT_STATUS,Values=FAILED`.
**Operational rule: alert on `FailedStackInstancesCount > 0`, never on operation status.**

**(f) Hard limits** (https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cloudformation-limits.html):

| Quota | Value |
|---|---|
| Stack sets per administrator account | 1,000 |
| Stack instances per stack set | 100,000 |
| Concurrent stack-instance operations per Region per admin account | 10,000 |
| Queued operations per stack set | 10,000 |
| Auto-deployment dependencies | 10 per StackSet, 100 per account |
| Resources per template | 500 |
| Template body in request / via S3 | 51,200 bytes / 1 MB |
| Stacks per account | 2,000 |

**Blocking constraint:** "StackSets does not currently support creating or updating stack
sets with **service-managed** permissions from templates that contain **macros**" (including
`Transform:` — so no SAM, no `AWS::LanguageExtensions`) — same quotas page. Write plain
CloudFormation for org-scale log onboarding.

### A2. AWS Organizations organization-wide CloudTrail

**(a) Mechanism — this is the strongest "future accounts are automatic" story in any cloud.**
Verbatim: "If an AWS account is added to an organization, the organization trail and
service-linked role are added to that AWS account, and logging starts for that account
automatically in the organization trail. If an AWS account is removed from an organization,
the organization trail and service-linked role are deleted from the AWS account that is no
longer part of the organization. However, log files for the removed account that were created
before the account's removal remain in the Amazon S3 bucket."
Source: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-trail-organization.html

**(b) Exact flags.**
```
aws organizations enable-all-features
aws organizations enable-aws-service-access --service-principal cloudtrail.amazonaws.com
aws cloudtrail create-trail --name my-trail --s3-bucket-name my-bucket \
  --is-organization-trail --is-multi-region-trail
aws cloudtrail start-logging --name my-trail          # create-trail does NOT start logging
```
To convert an existing single-account trail: `aws cloudtrail update-trail --name my-trail --is-organization-trail`
(management account only for that conversion).
Source: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-create-and-update-an-organizational-trail-by-using-the-aws-cli.html

**Which account creates it.** "You must sign in with the management account or a delegated
administrator account associated with an organization to create an organization trail."
Console-created org trails are always **multi-Region**; single-Region org trails are
CLI-only. Delegated admin: max **three** CloudTrail delegated administrators per
organization; the **management account remains the owner** of any org trail the delegated
admin creates, and removing the delegated admin does **not** delete the trail. Only the
management account can convert an org trail back to an account trail.
Source: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-delegated-administrator.html

**The bucket-policy trap (the documented AccessDenied).** Member-account events do **not**
arrive under `AWSLogs/<memberAccountId>/`. The org trail writes to
`arn:aws:s3:::bucket/AWSLogs/o-<organizationID>/*`, and the required policy pins
`aws:SourceArn` to the **management account's** trail ARN:
"In an organization trail, the value of `aws:SourceArn` must be a trail ARN that is owned by
the management account, and uses the management account ID." The org bucket policy therefore
has *three* statements — `GetBucketAcl`, a `PutObject` for `AWSLogs/<managementAccountID>/*`,
and `AWSCloudTrailOrganizationWrite20150319` for `AWSLogs/o-<orgID>/*`.
Source: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/create-s3-bucket-policy-for-cloudtrail.html#org-trail-bucket-policy

This is exactly where teams get burned: a bucket policy written in the shape of a per-account
log destination is missing the `AWSLogs/o-<orgID>/*` statement, so the management account's
`PutObject` for every member account is denied. The contrast is exact and worth showing a
customer: VPC Flow Logs deliver to
`bucket-and-optional-prefix/AWSLogs/{account_id}/vpcflowlogs/{region}/{year}/{month}/{day}/`
— the *producing* account's own ID in the path
(https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-s3-path.html) — whereas an
organization trail writes under the **organization** ID and authorizes against the
**management account's** trail ARN. A policy generalized from the flow-log shape is therefore
wrong in both the Resource path and the condition key.

**(e) Failure mode: SILENT AT PROVISIONING, discoverable only by polling.** This is the
worst-behaved item on this page. Verbatim: "CloudTrail creates organization trails in member
accounts **even if a resource validation fails**. Examples of validation failures include: an
incorrect Amazon S3 bucket policy; an incorrect Amazon SNS topic policy; inability to deliver
to a CloudWatch Logs log group; insufficient permission to encrypt using a KMS key."
The trail is created, reports as existing in every member account, and delivers nothing.

Exact signatures (https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-troubleshooting.html):
```
aws cloudtrail get-trail-status --name my-trail
  LatestDeliveryError                → the S3 error (e.g. AccessDenied) — S3 destination
  LatestCloudWatchLogsDeliveryError  → CloudWatch Logs role policy problem
  LastNotificationError: AuthorizationError → SNS topic policy problem
```
The console shows a warning on the trail's details page; `SNS authorization failed` is the
console string for the SNS case. **Any org-scale onboarding runbook must include a
`get-trail-status` assertion after creation — creation success proves nothing.**
Cost note from the same doc: a misconfigured trail retries delivery for **30 days** and those
attempts are billable.

Two more silent-ish gaps worth pre-empting:
- **Opt-in Regions.** "If the organization trail is multi-Region and the home Region **is** an
  opt-in Region, member accounts will not send activity to the organization trail unless they
  opt into the AWS Region where the multi-Region trail was created." → **never home an org
  trail in an opt-in Region** (e.g. eu-south-2, me-central-1). Home it in a default-enabled
  Region.
- **SCP / org resource-based policy conflict.** If the organization's resource-based policy
  denies an action allowed to `AWSServiceRoleForCloudTrail` (e.g. `organizations:DescribeOrganization`),
  CloudTrail cannot perform it — also silent.

**(f) Hard limits — CloudTrail** (https://docs.aws.amazon.com/awscloudtrail/latest/userguide/WhatIsCloudTrail-Limits.html;
"CloudTrail has no adjustable quotas"):

| Resource | Quota |
|---|---|
| **Trails per Region** | **5** — cannot be increased |
| Event data stores per Region | 10 (includes organization event data stores) |
| Event selectors per trail | 5 |
| Data resources across all event selectors in a trail | 250 |
| Advanced event selector conditions | 500 values across all advanced event selectors |
| CloudTrail file size to S3 | 50 MB before gzip compression |
| Event size | 256 KB (events over 256 KB are not sent to CloudWatch Logs or EventBridge) |

**The question that actually matters for a customer who already has per-account trails —
does the org trail copy consume a member account's 5-trail quota? — has a favourable
documented answer:**
> "CloudTrail limits the number of trails that can be created in each Region. You cannot exceed
> this limit in the Region where you create the organization trail in the management account.
> **However, the trail will be created in the member accounts even if member accounts have
> reached the limit of trails in a Region.**"
> — https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-an-organizational-trail-prepare.html

So the org trail is not blocked by a member account that is already at 5 trails; only the
**management account's** own quota is a hard gate. Same page, the cost note to raise early:
"While the first trail of management events in any Region is free, **charges apply to
additional trails**" — a customer running per-account trails alongside a new org trail is
paying twice, and consolidating is the migration argument.

**(d) Deletion.** Deleting the org trail from the management/delegated-admin account removes
the trail copy and the service-linked role from every member account; prior logs stay in S3.
Member accounts cannot delete, stop, or modify an org trail — "users in member accounts do not
have sufficient permissions to delete organization trails, turn logging on or off, change what
types of events are logged, or otherwise change an organization trail in any way." That is a
genuine tamper-resistance property and is worth saying to a customer out loud. Note also: if
the creating account stops being the management account, "any organization trail created using
their account becomes a non-organization trail" — a silent scope collapse during a
re-parenting/merger.

### A3. AWS Security Lake as the alternative org-wide path

**What you get.** A managed data lake in your own account: automatic collection across
accounts and Regions, conversion to **Apache Parquet** and the **OCSF** schema, partitioning,
Glue Data Catalog + Lake Formation tables, lifecycle/retention/tiering, rollup Regions for
data residency, and subscriber access with "credentials needed between Security Lake and the
subscriber" created automatically. Native AWS sources: CloudTrail management + data events
(S3, Lambda), EKS Audit Logs, Route 53 resolver query logs, Security Hub CSPM findings, VPC
Flow Logs, WAFv2 logs.
Source: https://docs.aws.amazon.com/security-lake/latest/userguide/what-is-security-lake.html

**(a)+(b) Future accounts.** Auto-enrolment is a first-class API:
```
aws securitylake register-data-lake-delegated-administrator --account-id 123456789012
aws securitylake create-data-lake-organization-configuration \
  --auto-enable-new-account '[{"region":"us-east-1","sources":[{"sourceName":"ROUTE53"},{"sourceName":"SH_FINDINGS"},{"sourceName":"VPC_FLOW"}]}]'
```
"Security Lake is automatically enabled in new accounts when the accounts are added to the
organization in AWS Organizations."
Source: https://docs.aws.amazon.com/security-lake/latest/userguide/multi-account-management.html

**(c) Existing accounts — the documented gotcha.** "Security Lake ingests data based on these
settings for **new accounts only, not existing accounts**." Existing accounts must be enabled
explicitly. So the auto-enable config is *not* a backfill and *not* idempotent coverage.

**(d) Deletion.** `delete-data-lake-organization-configuration --auto-enable-new-account …`
removes a source from the new-account config without touching existing collection. Far more
destructive: "Removing the delegated Security Lake administrator **deletes your data lake and
disables Security Lake for the accounts in your organization**", and it can only be done
programmatically (`deregister-data-lake-delegated-administrator`), not in the console.

**What it costs you in flexibility** (the honest trade):
- **OCSF is mandatory**, not optional. Data is normalized on the way in. If your downstream
  pipeline has its own schema (as Abstract's ACS does), you are now translating OCSF→ACS
  rather than parsing the vendor-native record — a second lossy hop, and you inherit AWS's
  field-mapping decisions and their release cadence.
- **Only one delegated administrator per organization**, and it **cannot be the management
  account**. If another security tool already claimed that account pattern, you negotiate.
- **The delegated administrator is the same in every Region** — no regional split of ownership.
- Amazon **S3 Select is not supported** on the lake.
- Source set is fixed to the natively supported services plus custom sources you register
  yourself; you do not choose the partitioning, the file format, or the object layout.

**Recommendation shape:** org trail + S3 event notifications → SQS gives you the vendor-native
record and full control of the pipeline; Security Lake gives you managed normalization at the
cost of owning neither the schema nor the layout. For a log-onboarding product that already
normalizes, the org trail path is the better primitive and Security Lake is the "customer
already standardized on it" accommodation.

### AWS summary answer to the customer question
Yes to both, with one caveat each. Deploy to all accounts at once: `create-stack-instances`
against the OU. Future accounts automatic: `--auto-deployment Enabled=true` for your own
resources, and *inherently* automatic for the organization trail itself. The caveat is that
CloudTrail's org trail will happily be created everywhere and deliver nothing if the bucket
policy is missing the `AWSLogs/o-<orgID>/*` statement — so the runbook's last step is
`get-trail-status`, not "stack created".

---

## AZURE

### AZ0. Correction to the EXTERNAL-LANDSCAPE conclusion — verified independently

`docs/EXTERNAL-LANDSCAPE.md` says ALZ's `Deploy-Diagnostics-*` definitions are Log-Analytics-only
and deprecated, and concludes "Event Hub at scale means a custom `deployIfNotExists` policy.
There is no off-the-shelf path." **The first half is right; the conclusion needs narrowing.**

The ALZ finding is about the **Azure Landing Zones** policy set. Separately, the **Azure
Monitor first-party built-in catalog** contains a complete Event Hub family that ALZ does not
use. Verified against the authoritative source of the built-in catalog,
`Azure/azure-policy` `built-in-policies/` on `master`:

| Family | Count | Evidence |
|---|---|---|
| `DS_EH_*_DINE.json` — diagnostic settings → **Event Hub** | **140** | `built-in-policies/policyDefinitions/Monitoring/` |
| `DS_LA_*_DINE.json` — → Log Analytics | 140 | same folder |
| `DS_ST_*_DINE.json` — → Storage | 140 | same folder |

Sample, read directly: `DS_EH_keyvault-vaults_DINE.json` →
`"displayName": "Enable logging by category group for Key vaults (microsoft.keyvault/vaults) to Event Hub"`,
`"policyType": "BuiltIn"`, `"version": "1.2.0"`, no `deprecated` flag, parameters
`effect / diagnosticSettingName / categoryGroup / resourceLocation / eventHubAuthorizationRuleId / eventHubName`.
Source: https://github.com/Azure/azure-policy/blob/master/built-in-policies/policyDefinitions/Monitoring/DS_EH_keyvault-vaults_DINE.json

And there are **two first-party built-in INITIATIVES** that bundle them:

| Initiative | GUID | Members | Version |
|---|---|---|---|
| Enable **allLogs** category group resource logging for supported resources to **Event Hub** | `85175a36-2f12-419a-96b4-18d5b0096531` | 140 | 1.0.0 |
| Enable **audit** category group resource logging for supported resources to **Event Hub** | `1020d527-2764-4230-92cc-7035e4fcf8a7` | 69 | 1.1.0 |

Sources: https://github.com/Azure/azure-policy/blob/master/built-in-policies/policySetDefinitions/Monitoring/AzureMonitor_DiagSettings_eventHub_allLogs.json
· https://github.com/Azure/azure-policy/blob/master/built-in-policies/policySetDefinitions/Monitoring/AzureMonitor_DiagSettings_eventHub_audit.json
Microsoft documents this path explicitly: "A set of built-in initiatives is available to help
you apply diagnostic settings for various destinations. Each destination type has a unique
initiative for the `allLogs` and `audit` category groups."
Source: https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings-policy-built-in

**So: do NOT fork 140 policies.** Assign the built-in initiative. Fork only for the three
genuine gaps below. This is a meaningful reduction in the Azure build.

**The three genuine gaps (fork/custom required):**
1. **Activity Log → Event Hub.** No built-in DINE policy exists for the subscription-scope
   Activity Log to Event Hub. The `Monitoring` folder's activity-log built-ins
   (`ActivityLog_CaptureAllCategories`, `ActivityLog_CaptureAllRegions`,
   `Logprofile_activityLogs_Audit`, …) are **audit** effects, not deploy. Verified by
   enumerating the folder. This is the highest-value Azure log for security and it is the
   one you must write yourself (a `deployIfNotExists` with
   `"deploymentScope": "Subscription"` creating `Microsoft.Insights/diagnosticSettings` at
   subscription scope).
2. **Resource types absent from the 140.** Confirmed missing from the Event Hub family and
   from Microsoft's own "Supported resources" table: `microsoft.web/sites` (App Service and
   Function App — these have LA-only built-ins, `DiagSettings_logAnalytics_app-service_DINE`
   / `_function-app_DINE`, with **no Event Hub counterpart**), and
   `microsoft.storage/storageAccounts` (blob/file/queue/table service logs). For a security
   pipeline both are material omissions.
3. **Microsoft Entra ID tenant logs.** These are `microsoft.aad/diagnosticSettings` at
   **tenant** scope, not an ARM resource inside a subscription, so Azure Policy cannot reach
   them at all. (`microsoft.aad/domainservices` in the 140 is **Entra Domain Services**, a
   different thing.) This independently corroborates EXTERNAL-LANDSCAPE's note that
   `azurerm_monitor_aad_diagnostic_setting` is separate and unmodularized — it is a
   one-per-tenant hand-placed resource, not a policy target.

### AZ1. deployIfNotExists at management-group scope

**(a) Mechanism for future subscriptions.** Management group assignments cascade:
"When you organize subscriptions into management groups, the governance conditions that you
apply cascade by inheritance to all associated subscriptions." And critically:
"**New subscriptions automatically default to the root management group when they're created.**"
Source: https://learn.microsoft.com/en-us/azure/governance/management-groups/overview

**Read that carefully — it is the whole Azure answer, and it is a trap.** A new subscription
inherits assignments made at the **root** management group, and *only* those, because that is
where it lands. An assignment on `mg-landing-zones` or `mg-corp` does **not** cover a new
subscription until someone moves it there. Two viable designs:
- Assign the initiative at the **Tenant Root Group** — universal coverage, but Microsoft
  warns "Any assignment of user access or policy on the root management group applies to all
  resources within the directory… User access and policy assignments should be 'must have'
  only at this scope."
- Assign lower and rely on a subscription-vending process that parents new subscriptions into
  the right MG. This is what real landing-zone estates do — but it means "automatic" is a
  property of the customer's **vending pipeline**, not of Azure. Ask the customer which one
  they have; if the answer is "we create subscriptions in the portal", only a root-MG
  assignment gives them what they asked for.

Once a subscription *is* in scope, coverage of resources inside it is automatic: DINE
"runs after a configurable delay when a Resource Provider handles a create or update
subscription or resource request and returned a success status code", default
`evaluationDelay: PT10M`.
Source: https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists

**(b) Exact arguments.**
```bash
# Assign the built-in Event Hub allLogs initiative at a management group, one region
az policy assignment create \
  --name diag-eh-eastus \
  --policy-set-definition 85175a36-2f12-419a-96b4-18d5b0096531 \
  --scope /providers/Microsoft.Management/managementGroups/<mgId> \
  --mi-system-assigned --location eastus \
  --params '{
    "resourceLocation": {"value": "eastus"},
    "eventHubAuthorizationRuleId": {"value": "/subscriptions/<subId>/resourceGroups/<rg>/providers/Microsoft.EventHub/namespaces/<ns>/authorizationrules/<rule>"},
    "eventHubName": {"value": "Monitoring"},
    "categoryGroup": {"value": "allLogs"}
  }'
```
Terraform: `azurerm_management_group_policy_assignment` with `identity { type = "SystemAssigned" }`,
`location`, and `parameters` as a JSON string.

**(c) THE SILENT FAILURE — existing resources.** This is the single most important Azure fact
for a customer conversation, and Microsoft states it twice:
> "During an evaluation cycle, policy definitions with a DeployIfNotExists effect that match
> resources are marked as **non-compliant, but no action is taken on that resource**. Existing
> non-compliant resources can be remediated with a remediation task."
> — https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deploy-if-not-exists
> "Without a remediation task, the initiative or policy assignment applies **only to new
> resources created after the assignment**."
> — https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings-policy-built-in

The assignment goes green-ish, the compliance dashboard shows the estate, and **not one byte
of log from any pre-existing resource moves**. Nothing errors. Fixing it:
```bash
az policy state trigger-scan --resource-group <rg>          # force evaluation
# Remediation is PER MEMBER POLICY, not per initiative — 140 tasks for the full initiative:
az policy remediation create -g <rg> --policy-assignment <name> \
  --name rem-keyvault --definition-reference-id keyvault-vaults \
  --resource-discovery-mode ReEvaluateCompliance
```
Microsoft's own doc ships a `for` loop over `policyDefinitionReferenceId` to do all of them —
that loop *is* the product experience. And note the portal shortcut is unavailable at the
scope you care about: "This is the most streamlined approach… and is supported for policies
assigned on a *subscription*. For policies assigned on a **management group**, remediation
tasks should be created using Option 1 or Option 2 **after** evaluation has determined
resource compliance."
Source: https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources

**(d) Someone deletes the diagnostic setting.** It is **not** re-created automatically. The
next evaluation cycle (at most 24 hours) marks the resource non-compliant, and per the rule
above "no action is taken on that resource". Self-healing requires another remediation task.
Practical answer: **Azure does not self-heal deletion — it only self-reports it**, so build a
scheduled remediation (or alert on the compliance state) rather than promising the customer
it repairs itself. Related trap from the Azure Monitor docs: "Delete any diagnostic settings
for a resource if you delete or rename that resource… If the diagnostic setting isn't removed
and this resource is re-created, any diagnostic settings for the deleted resource could be
applied to the new one."

**(e) Missing-permission failure mode.** The identity model, verbatim: "When Azure Policy
starts a template deployment when evaluating `deployIfNotExists` policies… it does so using a
managed identity associated with the policy assignment… The managed identity needs to be
assigned the minimum Azure RBAC role required to remediate resources."

The Event Hub built-ins declare exactly two roles in `roleDefinitionIds` (read from
`DS_EH_network-networksecuritygroups_DINE.json`):

| GUID | Role | Verified at |
|---|---|---|
| `92aaf0da-9dab-42b6-94a3-d43ce8d16293` | **Log Analytics Contributor** (grants `Microsoft.Insights/diagnosticSettings/*`) | https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/monitor |
| `f526a384-b230-433a-b45c-95f59c4a2dec` | **Azure Event Hubs Data Owner** | https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/analytics |

*(Note the counter-intuitive one: it is **Log Analytics Contributor**, not Monitoring
Contributor, even for the Event Hub destination.)*

**When the Event Hub namespace lives OUTSIDE the assignment scope — which is the normal
central-collector topology — the roles are NOT granted automatically.** Microsoft enumerates
this scenario by name:
> "If the managed identity does not have the permissions needed to execute the required
> remediation task, it will be granted permissions *automatically* **only through the portal**.
> … For all other methods, the assignment's managed identity must be manually granted access
> through the addition of roles, **or else the remediation deployment will fail**.
> Example scenarios that require manual permissions: If the assignment is created through an
> Azure SDK; **If a resource modified by `deployIfNotExists` or `modify` is outside the scope
> of the policy assignment**; If the template accesses properties on resources outside the
> scope of the policy assignment."
> — https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources

So: **portal assignment = auto-granted; Terraform/CLI/Bicep/pipeline assignment = you must
create the role assignment on the Event Hub namespace yourself.** Every IaC-driven deployment
hits this. The built-in policies do carry
`"assignPermissions": true` on the `eventHubAuthorizationRuleId` parameter — but that metadata
flag is the *portal's* instruction to auto-grant, so it does nothing on the IaC path.

**Failure signature: LOUD, but at remediation time, not assignment time.** The assignment
succeeds. The deployment inside the remediation task fails with the standard ARM authorization
error:
```
AuthorizationFailed: The client '<principalId>' with object id '<principalId>' does not have
authorization to perform action 'Microsoft.Insights/diagnosticSettings/write' over scope
'<resourceId>' or the scope is invalid.
```
and, when the failure is on a *linked* resource (the Event Hub in another subscription),
`LinkedAuthorizationFailed`. Where to look: Policy → Remediation → the task → per-resource
**Related events**, or `az policy remediation list` / the deployment history.
*Unverified:* the exact `AuthorizationFailed` / `LinkedAuthorizationFailed` strings above are
the standard ARM error shapes and are widely reported for this specific case, but I could not
find them quoted verbatim in a Microsoft doc page for the diagnostic-settings scenario —
treat the error *codes* as reliable and the full sentence as illustrative.
Corroborating (non-vendor): https://www.bagh.co.uk/post/azure-policy-dine-permissions

**(f) Hard limits and quotas.**

Azure Policy (https://learn.microsoft.com/en-us/azure/governance/policy/overview):

| Where | What | Max |
|---|---|---|
| Scope (MG or subscription) | Policy definitions | 500 |
| Scope | Initiative definitions | 200 |
| Scope | **Policy or initiative assignments** | **200** |
| Initiative definition | Policies | 1,000 |
| Initiative definition | Parameters | 400 |
| Assignment | Exclusions (`notScopes`) | 400 |
| **Remediation task** | **Resources** | **50,000** |
| Policy definition | Parameters | 20 |

Management groups (https://learn.microsoft.com/en-us/azure/governance/management-groups/overview):
10,000 per directory; **6 levels of depth** (excluding root and subscription levels); one
parent each; ARM caches the hierarchy for **up to 30 minutes** after a move.

Diagnostic settings (https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings):
- **Each resource can have up to five diagnostic settings.** If a customer already has
  settings for Sentinel, a storage archive and two partners, you may be competing for the
  fifth slot.
- "A single diagnostic setting can define no more than one of each destination type."
- **"Event hubs must be in the same region as the resource that you're monitoring if the
  resource is regional."** This is why every `DS_EH_*` policy carries a `resourceLocation`
  parameter and matches `"field": "location", "equals": "[parameters('resourceLocation')]"` —
  **one assignment per Azure region, each pointing at a namespace in that region.** A 20-region
  estate is 20 assignments and 20 Event Hub namespaces. Budget for this; it dominates the
  Azure design and the cost model.
- Cross-subscription is fine ("The destination doesn't have to be in the same subscription…"),
  cross-tenant needs **Azure Lighthouse**.
- Firewalled namespaces need **"Allow trusted Microsoft services to bypass this firewall"**,
  or delivery silently stops.
- Streaming to Event Hubs requires `Manage`, `Send`, and `Listen` on the namespace-level
  authorization rule, plus `ListKey` to set the setting.
- Compacted event hubs are **not** usable ("requires the message to have a partition key,
  which Azure Monitor doesn't include").
- Latency: "data should start flowing to your selected destinations **within 90 minutes**" —
  do not declare failure before then.

Evaluation timing: compliance re-evaluates on create/update, on new/updated assignment, and
"once every 24 hours". Budget 24h + remediation before a customer sees full coverage.

### Azure summary answer to the customer question
"All accounts at once" = assign the built-in Event Hub initiative at a management group **and
run a remediation task per member policy** — without the remediation task, existing resources
are reported non-compliant and silently left alone. "Future subscriptions automatic" = **only
if the assignment is at a scope the new subscription actually lands in**, which by default is
the Tenant Root Group. And "one assignment" is really "one assignment per region", because a
diagnostic setting to Event Hub must target a namespace in the monitored resource's own region.

---

## GCP

GCP is the cleanest of the four, and the reason is architectural: logs are *routed* by a
service that already sits above the project, so there is nothing to deploy into a project at
all. No per-project agent, no per-project stack, no per-project policy remediation.

### G1. Log Router aggregated sinks

**(a) Mechanism.** An aggregated sink "combine[s] and route[s] logs that are generated by the
Google Cloud resources in your organization or folder to a centralized location". Membership
is defined by **containment**, evaluated at routing time — the canonical statement is in the
`LogSink` API reference:
> "`includeChildren` boolean — Optional. This field applies only to sinks owned by
> organizations and folders. If the field is false, the default, only the logs owned by the
> sink's parent resource are available for export. If the field is true, then log entries
> from **all the projects, folders, and billing accounts contained in the sink's parent
> resource** are also available for export."
> — https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/organizations.sinks

**Are projects created later in scope? Yes — and the proof is structural, not textual.**
A `LogSink` has **no project-list field**. Scope is `parent` + `includeChildren`, resolved from
containment at routing time, so there is nothing that *could* go stale and no enumeration step
at creation time: a project created inside the org tomorrow is *contained in* the org,
therefore in scope, with nothing re-run. **This is the strongest structural answer of the four
clouds** precisely because membership is not a list. (For completeness on evidence quality:
Google states this as containment rather than temporally — I found no sentence containing the
words "projects created in the future" — but with no list to maintain, the missing sentence
does not weaken the conclusion.)
Source: https://docs.cloud.google.com/logging/docs/export/aggregated_sinks

**(b) Exact flag.**
```bash
gcloud logging sinks create SINK_NAME \
  pubsub.googleapis.com/projects/PROJECT_ID/topics/TOPIC_ID \
  --include-children \
  --organization=ORGANIZATION_ID \
  --log-filter='logName:"cloudaudit.googleapis.com"'
```
`--include-children` is required for an org/folder sink; swap `--organization=ORGANIZATION_ID`
for `--folder=FOLDER_ID` to scope to a folder. REST: `organizations.sinks.create` with
`includeChildren: true`. Terraform: `google_logging_organization_sink` with
`include_children = true` (and `terraform-google-modules/terraform-google-log-export`
exposes `include_children`, per EXTERNAL-LANDSCAPE — confirmed consistent).

**Intercepting sinks — read this before choosing.** `--intercept-children` (REST
`interceptChildren: true`) makes the aggregated sink *steal* matching entries:
> "When an intercepting sink in a resource matches a log entry, the log entry isn't sent to
> the sinks in child resources, with the exception that the log entry is always sent to the
> `_Required` log sink in the resource where the log entry originates."
> — https://docs.cloud.google.com/logging/docs/routing/overview

Restrictions: the sink must also have `includeChildren` true, and **the destination must be a
Cloud project** (not Pub/Sub directly). Use a *non*-intercepting sink for a security pipeline —
intercepting will break the project team's own log-based metrics and alerts, which is a
customer-relationship incident, not a technical one.

**(c) Existing projects.** No remediation concept exists and none is needed: existing projects
are already contained. There is one real limit — the sink routes only entries written *after*
the sink exists, so this is coverage-from-now, not backfill. (Google offers a separate
"batch and route logs retroactively" path for historical entries.)

**(d) Deleting the sink.** Routing stops for everything the sink covered; the destination
retains what it already received. There is no self-heal. The counterpart risk is subtler: a
project owner cannot delete or bypass an org-level aggregated sink from inside their project —
which is exactly the tamper-resistance property you want and worth stating to a customer.

**(e) Missing `roles/pubsub.publisher` on the writer identity — is it genuinely silent?
Partly. Correct the assumption before telling a customer it is.**

The mechanism first, verbatim:
> "`writerIdentity` string — Output only. An IAM identity—a service account or group—under
> which Cloud Logging writes the exported log entries to the sink's destination… **Until you
> grant this identity write-access to the destination, log entry exports from this sink will
> fail.**"
> — https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/organizations.sinks

Required grants by destination (https://docs.cloud.google.com/logging/docs/export/configure_export_v2):

| Destination | Role |
|---|---|
| Pub/Sub (and Splunk via Pub/Sub) | `roles/pubsub.publisher` |
| Cloud Storage bucket | `roles/storage.objectCreator` |
| BigQuery dataset | `roles/bigquery.dataEditor` |
| Cloud Logging bucket | `roles/logging.bucketWriter` |

The writer identity is a Google-managed service agent of the form
`serviceAccount:service-<numeric-id>@gcp-sa-logging.iam.gserviceaccount.com`, created for you.
`gcloud logging sinks create` prints it in the response — the doc's own instruction is: "If the
command response contains a JSON key labeled `writerIdentity`, then grant the service account
of the sink the permission to write to the sink destination."

**Silent in the ways that matter, but not undetectable:**
- `gcloud logging sinks create` **succeeds**. The sink exists, `gcloud logging sinks describe`
  shows it configured, there is no health or status field, and nothing in the sink's own
  surface says "broken". In that sense a customer watching the console sees green and gets
  nothing. **This is the failure people actually hit.**
- But GCP *does* emit three signals, which is more than Azure or AWS give you:
  1. **Metric** `logging.googleapis.com/exports/error_count` — "Number of log entries that
     failed to be routed", labelled by sink name and destination. Alert on this; it is the
     single best org-scale health check in any of the four clouds.
  2. **A sink error log**: query
     `logName:"logging.googleapis.com%2Fsink_error" resource.type="logging_sink" resource.labels.name="SINK_NAME"`.
  3. **An email**, from `logging-noreply@google.com`, subject
     `[ACTION REQUIRED] Cloud Logging sink configuration error` — "reported once per day per
     error group", so up to 24h late and easily filtered into oblivion by a shared mailbox.
  Source: https://docs.cloud.google.com/logging/docs/export/troubleshoot

  So the accurate customer sentence is: *"Creation will succeed and the sink will look healthy;
  you find out from `exports/error_count` or a once-a-day email, not from the sink itself.
  We wire the metric alert as part of onboarding."*

Also silent: **quota exhaustion**. "When sinks write log entries, destination-specific quotas
apply to the Google Cloud projects in which the sinks were created. If the quotas are
exhausted, then the sink stops routing log entries" — same troubleshooting page. Pub/Sub
publish quota in the *destination* project is a real ceiling for a large org.

**(f) Hard limits** (https://docs.cloud.google.com/logging/quotas):

| Quota | Value | Notes |
|---|---|---|
| Sinks | **200** per project | "Can be increased to 4,000. This quota also applies to billing accounts, folders, and organizations and **isn't hierarchical**." |
| Sink inclusion filter length | 20,000 characters | Cannot be increased |
| Sink exclusion filter length | 20,000 characters | Cannot be increased |
| Exclusion filters per sink | **50** | Cannot be increased — "If you need more than 50 exclusion filters, then refine the inclusion filter" |
| Log buckets | 100 per project | Increasable to 2,500 |
| Timestamp window | discarded if older than retention or **>24h in the future** | https://docs.cloud.google.com/logging/docs/routing/overview |

### G2. Data Access audit logs — the volume and cost decision

**Off by default, and this is the biggest coverage gap customers don't know they have.**
> "Except for BigQuery, Data Access audit logs are disabled by default **because they can
> generate large volumes of data**. To record Data Access audit logs for Google Cloud services
> other than BigQuery, you must explicitly enable them. Data Access audit logs are written to
> the Google Cloud project whose data is accessed. **Enabling these logs might result in your
> Google Cloud project being charged for additional log usage.**"
> — https://docs.cloud.google.com/logging/docs/audit

For contrast, the log types you get for free and cannot turn off:
- **Admin Activity** — "always written; you can't configure, exclude, or disable them. Even if
  you disable the Cloud Logging API, Admin Activity audit logs are still generated."
- **System Event** — "always written; you can't configure, exclude, or disable them."
- **Policy Denied** — "generated by default and your Google Cloud project is charged for log
  storage. You can't disable Policy Denied audit logs, but you can use exclusion filters."

**How to turn Data Access on, org-wide.** Via IAM policy `auditConfigs`, which is *hierarchical
and union-based*: set it once at the organization and every folder and project below inherits
it, and a project **cannot** opt out.
```json
"auditConfigs": [
  { "service": "allServices",
    "auditLogConfigs": [
      { "logType": "ADMIN_READ" },
      { "logType": "DATA_READ",  "exemptedMembers": ["serviceAccount:noisy-sa@..."] },
      { "logType": "DATA_WRITE" }
    ] }
]
```
`gcloud organizations get-iam-policy ORG_ID > p.yaml` → edit → `set-iam-policy`.
> "You can enable Data Access audit logs for specific Google Cloud services, but you **can't
> disable** Data Access audit logs for Google Cloud services that are enabled in the broader
> configuration."
> — https://docs.cloud.google.com/logging/docs/audit/configure-data-access

Three traps on that page worth carrying into a runbook:
- `allServices` + `DATA_READ` across a large org is the single fastest way to blow up a
  logging bill. Stage it: `ADMIN_READ` org-wide first (cheap, high signal), then `DATA_READ`
  on the services that matter (`storage.googleapis.com`, `cloudkms.googleapis.com`,
  `secretmanager.googleapis.com`, `iam.googleapis.com`), never blanket.
- Adding an `exemptedMembers` entry **enables** the associated log type as a side effect, even
  if it was previously disabled.
- Enabling Data Access logs for Cloud Storage objects can cause `403: Forbidden` on
  authenticated browser downloads — a user-visible regression, not just a cost one.

Access note for the customer's own analysts: `roles/logging.viewer` alone **cannot** read Data
Access logs in `_Default`; that needs `roles/logging.privateLogViewer`.

### G3. Exclusion filters and hierarchy control
Exclusions live on the sink (50 max, 20,000 chars) and on the org/folder `_Default` sink.
The documented pattern for carving out a project is an exclusion filter of
`logName:projects/PROJECT_ID` on the aggregated sink. Note the cost caveat: "Using exclusion
filters doesn't reduce the rate of write requests because log entries are excluded **after**
the `entries.write` request is made" — exclusions cut storage/routing, not ingestion quota.
Source: https://docs.cloud.google.com/logging/quotas

There is no Organization Policy constraint that governs sink creation as such; hierarchy
control is done with IAM on `roles/logging.configWriter` plus, where you need it,
intercepting sinks.

### GCP summary answer to the customer question
Yes, and with the least machinery: one org-level aggregated sink with `--include-children`
covers every current project and every project created afterwards, because scope is
containment rather than a list. The two things to get right are the writer identity's
`roles/pubsub.publisher` grant on the destination topic (creation succeeds without it and the
sink looks healthy — alert on `exports/error_count`) and a deliberate, staged decision about
Data Access audit logs, which are off by default and are the expensive half of the telemetry.

---

## OCI

OCI is the odd one out, and not for the reason people expect. The problem is not that the
primitives are missing — Connector Hub is a real, well-built pipe. The problem is that OCI's
unit of isolation is the **tenancy**, and Connector Hub is **regional and per-tenancy**, so
"org-wide" is a policy-and-multiplication exercise rather than a single switch.

### O1. Connector Hub — sources and targets

Formerly Service Connector Hub; the Terraform resource is still `oci_sch_service_connector`
and the CLI is still `oci sch service-connector` (consistent with EXTERNAL-LANDSCAPE).
Source: https://docs.oracle.com/en-us/iaas/Content/connector-hub/overview.htm

| Source \ Target | Functions | Log Analytics | Monitoring | Notifications | Object Storage | Streaming |
|---|---|---|---|---|---|---|
| **Logging** | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| **Monitoring** | ✔ | – | – | – | ✔ | ✔ |
| **Queue** | ✔ | – | – | ✔ | ✔ | ✔ |
| **Streaming** | ✔ | ✔ | – | ✔ | ✔ | ✔ |

Sources: Logging, Monitoring, Queue, Streaming. Targets: Functions, Logging Analytics,
Monitoring, Notifications, Object Storage, Streaming. An optional **task** (a log filter, or a
Function) sits between source and target. Trigger is "continuous". Delivery is
**"at least once"** — build the consumer idempotent.

**For a SIEM/log-pipeline the answer is Logging → Streaming**, because Streaming is Kafka-API
compatible (below) and gives the consumer replay/backpressure. Logging → Object Storage is the
alternative but see O5 for why it is worse than it looks.

### O2. Compartment hierarchy — the crux, stated precisely

**(a) There IS a hierarchy mechanism, and it is a magic log group ID, not a flag.** A
Connector Hub logging source is `{compartmentId, logGroupId, logId}`. Setting
`logGroupId` to the literal string **`_Audit_Include_Subcompartment`** against the **tenancy
(root compartment) OCID** captures audit logs for that compartment **and all its
sub-compartments**. Oracle's own tutorial uses exactly this:
```bash
oci sch service-connector create --display-name XTenancyConnectorHub \
  --compartment-id <ConnectorHub-Compartment_OCID> \
  --source '{ "kind": "logging",
              "logSources": [ { "compartmentId": "<SourceTenant_OCID>",
                                "logGroupId": "_Audit_Include_Subcompartment" } ] }' \
  --target '{ "kind": "streaming", "streamId": "<TargetTenant-Stream_OCID>" }'
```
Source: https://docs.oracle.com/en/learn/cross-tenency-ch-stream/index.html

**So a compartment tree is covered by ONE connector, and compartments created later inside
that tree are included** — because, as with GCP, the selector is containment rather than an
enumerated list. **Note this is documented in an Oracle Learn tutorial and in the API's
`logGroupId` field, not in the Connector Hub console reference page** — the console page for
"Configure source connection" lists only *Compartment name / Log group / Logs* with no
child-compartment option. Anyone reading only the console docs will conclude, wrongly, that
OCI needs one connector per compartment. Flag this in the runbook.

**The important caveat: `_Audit_Include_Subcompartment` is for `_Audit`.** For **service logs
and custom logs** (Object Storage read/write logs, VCN flow logs, Load Balancer logs, OKE
logs), there is no subcompartment-inclusive equivalent — Oracle's same tutorial handles them
with a separate connector whose `logSources` enumerate `{compartmentId, logGroupId, logId}`
explicitly, and instructs you to "Create a log group and enable the required logs before
running the following command". **Non-audit logs are therefore a per-log-group enumeration,
and new log groups are NOT picked up automatically.** This is the real OCI gap and it should
be stated to a customer plainly rather than glossed.

**(b/c) Multiplication — what "org-wide" actually costs in OCI.**
- **Per region.** "Connector Hub limits are **regional**", and Oracle states outright:
  "**The OCI Connector Hub service does not support cross-region connector hub as of now.**"
  One connector per region, always. There is no OCI equivalent of an AWS multi-Region trail
  or a GCP org sink that spans regions.
- **Per tenancy.** Cross-tenancy works, but only via IAM `Endorse`/`Admit`/`Define`
  statements agreed by both sides, written **"in the root compartment of the tenancy, not in
  any child compartment"**, and — critically — "**You must use the OCI SDK, CLI, or API to
  create a cross-tenancy connector**", i.e. the console cannot do it.
- **Net:** for T tenancies × R regions the connector count is **T × R** (audit), plus more for
  service logs. A 3-tenancy, 4-region customer is 12 connectors minimum before you have
  touched non-audit logs.

**Verdict on "is there a genuine org-wide equivalent?"** — **No.** There is a genuine
*compartment-tree*-wide equivalent for audit logs (`_Audit_Include_Subcompartment`), which is
better than the "one connector per compartment" answer people usually give. But there is no
cross-region and no single cross-tenancy construct, so the honest sentence is: *"one connector
covers a whole compartment tree including compartments you create later; you need one per
region and per tenancy, and non-audit logs are enumerated per log group."*

**(d) Deleting the connector.** Routing stops; nothing self-heals; already-delivered data
stays in the target. There is no policy engine re-creating it. Also note a live-config hazard:
"When a source, task, or target configuration is updated, the [connector is] internally
reset" — an edit is not a hot patch, and a Streaming source resumes "from the next position in
the stream or the oldest available data in the stream, depending on the stream's retention
period", so an edit can duplicate or skip.

**(e) Failure mode — the loudest of the four clouds, with one gap.**
Connector Hub actively gives up and tells you:
> "Warning announcements, followed by automatic deactivation, occur for connectors that
> continuously fail because of the following conditions: **404 errors**; **502 errors for a
> function target or function task**. After **four consecutive days** of these failure
> conditions, Connector Hub sends a **warning announcement** indicating the possibility of a
> future deactivation… After **seven consecutive days**… Connector Hub **automatically
> deactivates the connector** and sends an announcement indicating the deactivation."
> — https://docs.oracle.com/en-us/iaas/Content/connector-hub/overview.htm

**Read the gap: 401/403 authorization failures are NOT in that list.** So the exact scenario
this document is about — the org-scale identity missing a permission — is *not* covered by
auto-deactivation. What happens instead is head-of-line blocking: "If a move operation fails,
then the connector retries that operation. **The connector doesn't move subsequent batches of
data until the retried operation succeeds.** If the move operation continues to fail beyond the
source's retention period, then that batch of data isn't delivered." A connector with a missing
`use stream-push` policy therefore **stalls silently and then starts losing data at the
source's retention horizon**, with no announcement. *Unverified:* the precise HTTP status/error
string surfaced for an IAM denial is not documented on the overview or troubleshooting pages;
treat "not auto-deactivated, stalls, then drops past retention" as the verified behaviour and
the specific error text as unknown.

Mitigation, and it is not on by default: enable **connector service logs** (log category
**Connector Tracking**) when creating the connector — "(Optional) To enable service logs for
the new connector, select the **Logs** switch" — default retention 30 days. Turn this on in
every deployment; without it you are blind.

The required policies are all of the `request.principal.type='serviceconnector'` shape, e.g.
for a Streaming target:
```
Allow any-user to use stream-push in compartment id <target_stream_compartment_OCID>
  where all { request.principal.type='serviceconnector',
              target.stream.id='<stream_OCID>',
              request.principal.compartment.id='<serviceconnector_compartment_OCID>' }
```
Note the Logging source line in Oracle's own table: "**No default policies are offered. Must
have read access to specified logs.**" — the one policy you most need is the one OCI will not
offer to create for you.

**(f) Hard limits** (https://docs.oracle.com/en-us/iaas/Content/General/Concepts/servicelimits.htm):

| Limit | Value |
|---|---|
| **Connectors** (`service-connector-count`) | **20 per region** (Universal Credits and PAYG); **5** on Trial. "Connector Hub limits are regional." |
| Log groups (`log-group-count`) | 100 per region |
| Log objects (`log-count`) | 500 per region |
| Notifications target message size | 128 KB — "Any message that exceeds the maximum size is dropped" |
| Latency | Logging→Notifications "up to a few minutes"; Streaming→Function→Object Storage "up to 17 minutes depending on the task and target batch size configurations" |

**20 connectors per region is the binding constraint** for a multi-tenancy consolidation
design. Count them before promising an architecture.

### O3. OCI Audit — on by default, fixed retention

> "the Oracle Cloud Infrastructure Audit service… **automatically records calls to all
> supported Oracle Cloud Infrastructure public application programming interface (API)
> endpoints as log events. Currently, all services support logging by Audit. Object Storage
> service supports logging for bucket-related events, but not for object-related events.**"
> — https://docs.oracle.com/en-us/iaas/Content/Audit/Concepts/auditoverview.htm

So: **audit is on by default, no enablement step, no per-compartment switch** — the best
default posture of the four clouds. Two consequences:
- **Object data-plane activity is not in Audit.** The OCI analogue of "S3 data events" is
  Object Storage **service logs** (read/write access logs) in the Logging service, enabled
  **per bucket**, in a log group — and those are exactly the non-audit logs that
  `_Audit_Include_Subcompartment` does *not* cover. This is the biggest practical coverage
  gap in an OCI onboarding.
- **Retention.** Current doc: "**365 days**", "Retention period is a **tenancy-level setting**.
  The value of the retention period setting affects all regions and all compartments", and
  "The retention period **cannot be changed**."
  Source: https://docs.oracle.com/en-us/iaas/Content/Audit/Tasks/settingretentionperiod.htm
  **Oracle's own current documentation contradicts itself here, so do not quote either page as
  settled fact.** The Audit overview page states "To **modify** the Audit log retention
  period, you must be a member of the Administrators group"
  (https://docs.oracle.com/en-us/iaas/Content/Audit/Concepts/auditoverview.htm), while the
  retention page states the period "**cannot be changed**". Separately, older material and the
  CIS OCI Benchmark control "Ensure audit log retention period is set to 365 days" come from an
  era when the default was 90 days and was tunable. **Verify against the customer's own tenancy
  details page** before asserting a retention figure or telling a compliance team their control
  is stale.

### O4. Is OCI Streaming genuinely Kafka-compatible?

**Yes, with named exclusions.**
> "Streaming is compatible with most Kafka APIs… Streaming is fully upstream compatible with
> the latest versions of Kafka APIs."
Supported: Producer (v0.10.0+), Consumer (v0.10.0+), Connect (v0.10.0.0+), Admin (v0.10.1.0+),
Group Management (v0.10.0+).
**Not supported: Kafka Streams, Compaction, Transactions, Dynamic Partition Addition,
Idempotent production.**
Source: https://docs.oracle.com/en-us/iaas/Content/Streaming/Tasks/kafkacompatibility.htm

Practical read: a standard consumer group works; **no exactly-once** (no transactions, no
idempotent producer) — pair "at least once" from Connector Hub with an idempotent sink and
dedupe on a stable event key.

**Auth model — SASL/PLAIN over TLS with an auth token as the password:**
```
bootstrap.servers = streaming.{region}.oci.oraclecloud.com:9092
security.protocol  = SASL_SSL
sasl.mechanism     = PLAIN
sasl.jaas.config   = org.apache.kafka.common.security.plain.PlainLoginModule required \
                     username="{tenancyName}/{username}/{streamPoolId}" password="{authToken}";
```
Source: https://docs.oracle.com/en-us/iaas/Content/Streaming/Tasks/kafkacompatibility_topic-Configuration.htm

Two details that cost people a day each:
- **The username format has two shapes.** The same page states "Your username must be in the
  following format: `tenancyName/domain/username/streamPoolId`" while the sample config uses
  `{tenancyName}/{username}/{streamPoolId}`. The four-part form applies to tenancies with
  **identity domains**; the three-part form to the older IAM. Try the domain-qualified form
  first on any tenancy created recently.
- The password is an **auth token** generated on the user's Console details page — a
  long-lived static credential, not a signed request. Create a dedicated user/group for it,
  and treat rotation as a scheduled task, because nothing expires it for you. Java clients can
  avoid the token entirely with **instance principal authorization**
  (`sasl.mechanism = OciMechanism.OCI_RSA_SHA256`) — prefer that where the consumer runs on
  OCI compute.

### O5. Object Storage S3 compatibility — can an S3-style reader ever work? **No.**

Say this plainly, because it determines whether an existing S3+SQS collector can be pointed at
OCI at all.

The OCI **Amazon S3 Compatibility API** supports: `DeleteBucket`, `GetLocation`, `HeadBucket`,
`GetService`, `ListObjects`, `PutBucket`; `BulkDelete`, `DeleteObject`, `GetObject`,
`HeadObject`, `PutObject`, `RestoreObjects`; the multipart family; and bucket tagging.
Source: https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/s3compatibleapi_topic-Amazon_S3_Compatibility_API_Support.htm

**`PutBucketNotification` / `GetBucketNotification` are not in the supported list** — and
neither is lifecycle, versioning, or website config. Oracle publishes a supported list rather
than an unsupported list, so this is *absence from an exhaustive supported set* rather than an
explicit "not supported" sentence; I could not find a page that names bucket notifications as
unsupported. Treat it as unsupported and verify with a single `PutBucketNotificationConfiguration`
call against a test bucket before committing an architecture.

**There is no S3-event-notification→queue equivalent.** The OCI-native path is the **Events**
service, and it differs in three ways that break a lift-and-shift:
> "Object Storage emits events for buckets and objects." … "**Objects don't emit events by
> default. Use the Console, CLI, or API to enable a bucket to emit events for object state
> changes.**" … "You can only deliver events to certain Oracle Cloud Infrastructure services
> with a rule. Use the following services to create actions: **Notifications, Streaming,
> Functions**."
> — https://docs.oracle.com/en-us/iaas/Content/Events/Concepts/eventsoverview.htm

1. It is **opt-in per bucket** ("Emit Object Events"), so it does not scale by containment.
2. Its targets are **Notifications, Streaming, or Functions** — there is **no queue target**
   (OCI Queue is a *source* for Connector Hub, not an Events action).
3. So the closest working shape is `Object Storage → Events rule → Streaming (Kafka)`, and
   your reader becomes a **Kafka consumer**, not an SQS poller.

**Conclusion for the collector design:** an S3-reader built on "SQS notification → GetObject"
cannot be repointed at OCI. Either (a) skip object notification entirely and use
**Connector Hub Logging → Streaming**, consuming with the Kafka client — the recommended
shape, since it avoids Object Storage as an intermediary altogether — or (b) if you must land
objects first (Connector Hub → Object Storage target), the reader has to **list-and-poll** the
bucket via the S3-compat `ListObjects`, with all the cost and latency that implies. Do not
promise a customer that the S3 collector "just works against OCI".

### OCI summary answer to the customer question
Partly. One connector covers a whole compartment tree — including compartments created later —
if the source is audit logs, via `logGroupId: "_Audit_Include_Subcompartment"`. But Connector
Hub is regional with no cross-region support and 20 connectors per region, cross-tenancy needs
`Endorse`/`Admit` policies and is CLI-only, and non-audit logs (including Object Storage
data-plane access logs) must be enumerated per log group and are not picked up automatically.
Audit itself is on by default with fixed 365-day retention, which is the best baseline of the
four clouds.

---

## CROSS-CLOUD COMPARISON

| Cloud | Mechanism | Flag / argument | Future accounts automatic? | Remediates existing? | Self-heals deletion? | Hard limits |
|---|---|---|---|---|---|---|
| **AWS** | CloudFormation StackSets (SERVICE_MANAGED) to an OU + AWS Organizations organization trail | `--auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false` · `aws cloudtrail create-trail --is-organization-trail --is-multi-region-trail` | **Yes.** StackSets deploys on account-add/move to a target OU or child OU with nothing re-run; the org trail adds the trail + SLR to a new account and "logging starts for that account automatically" | **Yes** — the initial `create-stack-instances` against the OU *is* the backfill; the org trail covers every member the moment it exists | **No** for StackSets (drift detected, not corrected; needs an update or a Config remediation). **Yes** for the org trail — member accounts cannot delete, stop or modify it at all | 1,000 stack sets/admin acct · 100,000 instances/stack set · 10,000 concurrent instance ops/Region · 500 resources/template · **no macros/Transform with service-managed** · CloudTrail: **5 trails/Region** (unadjustable) but an org trail **is still created in a member account already at the limit**; 10 event data stores/Region · 3 CloudTrail delegated admins |
| **AZURE** | Azure Policy `deployIfNotExists` at management-group scope — use the **built-in** Event Hub initiative `85175a36-…` (allLogs, 140 policies) or `1020d527-…` (audit, 69) | `az policy assignment create --policy-set-definition 85175a36-2f12-419a-96b4-18d5b0096531 --scope /providers/Microsoft.Management/managementGroups/<id> --mi-system-assigned --location <region> --params '{"resourceLocation":…,"eventHubAuthorizationRuleId":…}'` | **Conditional.** New subscriptions land in the **Tenant Root Group** by default, so only a root-scoped assignment is truly automatic; a child-MG assignment depends on the customer's subscription-vending process | **No, not without an explicit remediation task** — existing resources are marked non-compliant and "no action is taken". Remediation is **per member policy** (140 tasks) and the portal one-click path is subscription-only | **No.** Deletion → non-compliant at the next cycle (≤24h), never re-deployed without another remediation task | 200 assignments/scope · 500 policy defs/scope · 1,000 policies/initiative · 50,000 resources/remediation task · MG depth 6, 10,000 MGs · **5 diagnostic settings per resource** · **Event Hub must be in the monitored resource's region → one assignment per region** |
| **GCP** | Cloud Logging **aggregated sink** at org or folder | `gcloud logging sinks create NAME pubsub.googleapis.com/projects/P/topics/T --include-children --organization=ORG_ID` (REST `includeChildren: true`) | **Yes, structurally** — scope is containment ("all the projects, folders, and billing accounts **contained in** the sink's parent resource"), not an enumerated list, so there is nothing to go stale | **Yes** for coverage (existing projects are already contained); **no** for backfill — routing starts from sink creation | **No** — deleting the sink stops routing. But a project owner cannot delete or bypass an org-level sink from inside their project | 200 sinks/project-folder-org (→4,000 on request, **not hierarchical**) · 50 exclusion filters/sink · 20,000-char filters · entries >24h in the future discarded · Pub/Sub publish quota in the destination project |
| **OCI** | Connector Hub (`oci_sch_service_connector`): Logging → Streaming | `--source '{"kind":"logging","logSources":[{"compartmentId":"<tenancy>","logGroupId":"_Audit_Include_Subcompartment"}]}'` | **Partly.** New *compartments* inside the tree are covered for **audit** logs. New **regions** and new **tenancies** are not — no cross-region connector exists. Non-audit log groups are enumerated and not auto-included | **Yes** within the covered compartment tree — no remediation concept exists because nothing is deployed into the compartment | **No** — no policy engine re-creates a deleted connector | **20 connectors per region** (5 trial) · 100 log groups / 500 log objects per region · 128 KB Notifications message cap (oversize dropped) · **no cross-region Connector Hub** · cross-tenancy is CLI/SDK-only |

### Which cloud makes this easiest, and which hardest

**GCP is easiest, by a wide margin, and the reason is architectural rather than
feature-by-feature.** Its Log Router already sits above the project, so an aggregated sink is
one API call that deploys nothing into any project, needs no per-project identity, has no
remediation concept because there is nothing to remediate, and defines its scope by
containment rather than by a list — which is why "projects we create later" is a non-question
instead of a feature. It is also the only one of the four that ships a first-class health
signal for the exact failure this document is about, `exports/error_count`, so the missing
`roles/pubsub.publisher` grant is detectable in minutes rather than discovered in an incident.

**AWS is a close second and is the strongest where it matters most.** The organization trail
is the single best "future accounts are automatic" mechanism in any cloud — logging starts in a
new member account with no action at all, and member accounts cannot tamper with it — and
StackSets auto-deployment covers everything you must actually deploy. It loses to GCP on two
counts: the org trail is created successfully in every member account *even when the bucket
policy is wrong*, so provisioning success proves nothing and every runbook must end with
`get-trail-status`; and StackSets can report an operation as `SUCCEEDED` while instances failed
inside the failure tolerance, so you must alert on `FailedStackInstancesCount`, not on status.

**Azure is the hardest, and it is hardest for a reason that surprises people.** Contrary to the
common assumption — and this is the one place where our own prior landscape note needed
narrowing — Microsoft *does* ship 140 built-in Event Hub diagnostic-settings policies and two
built-in initiatives, so the 140-policy fork is unnecessary. What is genuinely hard is
everything around them: existing resources are marked non-compliant and silently left alone
until someone runs a remediation task **per member policy**; new subscriptions inherit only
what is assigned at the scope they actually land in, which by default is the Tenant Root Group;
the managed identity is auto-granted its roles **only through the portal**, so every IaC-driven
deployment must hand-create the role assignment on an Event Hub namespace that lives outside
the assignment scope; and because a diagnostic setting to Event Hub must target a namespace in
the monitored resource's own region, "one assignment" is really one assignment and one
namespace **per region**. Azure is the cloud where the demo works and the estate doesn't.

**OCI sits between Azure and AWS, and is better than its reputation.** The
`_Audit_Include_Subcompartment` selector gives a genuine whole-compartment-tree connector that
includes compartments created later, audit logging is on by default with fixed 365-day
retention (the best baseline of the four), and Connector Hub is the only service here that
proactively warns and then deactivates a persistently broken pipe. Its ceilings are structural
rather than fiddly: no cross-region connector, 20 connectors per region, cross-tenancy only via
`Endorse`/`Admit` policies and only from the CLI, non-audit logs enumerated per log group, and
no S3-style event notification — so an S3+SQS collector cannot be repointed at OCI and the
consumer must be a Kafka client instead.

**The one sentence that generalizes across all four:** in every cloud the create/assign call
succeeds while the data path is still broken — AWS creates the trail with a bad bucket policy,
Azure reports compliance state while deploying nothing, GCP creates a healthy-looking sink the
writer identity cannot write through, and OCI stalls a connector that lacks a `use stream-push`
policy without ever announcing it. **Onboarding is not done when the resource exists; it is
done when an assertion against the destination passes** — `get-trail-status`,
`az monitor diagnostic-settings list`, `exports/error_count`, and Connector Hub service logs
are the four checks, and they belong in the runbook, not in the postmortem.
