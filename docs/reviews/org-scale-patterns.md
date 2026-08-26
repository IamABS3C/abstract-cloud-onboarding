# Org-Scale Cloud Log Onboarding Patterns

status: in progress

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
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=true,DependsOn=ARN1,ARN2
```
(same doc). `Enabled=false` disables. In CloudFormation IaC the equivalent is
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
log destination (`AWSLogs/<accountId>/*`, `aws:SourceAccount` = the producing account — the
shape VPC Flow Logs and ELB logs use) is missing the `AWSLogs/o-<orgID>/*` statement, so the
management account's `PutObject` for every member account is denied.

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

