# Abstract AWS Launchpad — UX flows & in-app copy pack

Scope: local web app, two lanes (DevOps / Security) + Architecture Advisor. Voice: confident, precise, zero fluff, sentence case, security-literate. No exclamation marks except one on final success. All AWS account IDs and tenants below are placeholders (111122223333, `tnt_xxxx`) — never ship real customer values in copy.

---

## 1. Product map & lane flows

**Home screen** — title: **Abstract AWS Launchpad**. Subtitle: "Wire AWS log sources into Abstract — split cleanly between the team with AWS access and the team with the Abstract tenant." Three cards:
- **Start an onboarding (Security goes first)** → Phase 0. Card body: "Security mints the trust material — external ID and Abstract's per-tenant AWS account — then hands DevOps a prep pack."
- **DevOps lane** → "Generate and deploy the IAM role + infrastructure. No Abstract access needed."
- **Security lane** → "Import the handoff, validate the role, create the integration, verify events. No AWS access needed."
- Footer link: **Architecture Advisor** — "Not sure how to route S3 events? Start here."

### Phase 0 — Security prep (top of the Security lane; gate before Lane A)

**P0.1 Connect to Abstract** — Goal: authenticate to the tenant. Inputs: API key, environment (Prod/Dev). Validations: key verified via a live auth check; tenant name + vendor account ID displayed for confirmation. Error: `We couldn't verify this API key. Check the key and the environment (Prod vs Dev), then try again.` Success: "Connected to tenant **{tenant_name}** ({tenant_id})." 💡 API keys have no scopes — they inherit every permission you have. Mint a short-expiry key (days_to_expire) just for this onboarding and revoke it in the final step.

**P0.2 Fetch Abstract's AWS account for this tenant** — Goal: get the assume-role principal. Inputs: none (uses the platform's launch-url API with your key). Validation: response contains a 12-digit account ID. Error: `Couldn't fetch the Abstract AWS account ID for this tenant. This value is per-tenant and comes from the platform — retry, or check API status before falling back to support.` Success: "Abstract's AWS account for this tenant: **111122223333**. This is the only principal your role should trust." 💡 This ID differs per tenant — never copy it from another customer's onboarding or from docs.

**P0.3 Mint the external ID** — Goal: generate the confused-deputy guard. Inputs: none (Launchpad generates a UUID; regenerate allowed until export). Validation: UUID v4 format. Success: "External ID minted. Security owns this value — it travels to DevOps in the prep pack and comes back in the handoff for the create call." 💡 Treat the external ID like a shared secret with a short life, not like a password — it only works together with the role trust policy.

**P0.4 Export the prep pack** → **Handoff contract moment #1 (Security → DevOps).** Contents: `tenant_vendor_account_id`, `abstract_aws_account_id`, `external_id`, suggested template family/integration, `created_at`. Confirm dialog: "Export prep pack? It contains the external ID — share it over an approved channel, not public chat." Success toast: "Prep pack exported. Send it to the team with AWS access."

### Lane A — DevOps

**A1. Import prep pack** — Goal: load trust material. Inputs: prep-pack JSON (file or paste); manual-entry fallback. Validations: 12-digit account ID; UUID external ID; schema version. Errors: `This file isn't a Launchpad prep pack. Ask Security to export one from Phase 0, or enter the values manually.` / `External ID isn't a valid UUID. Don't invent one — it must be the exact value Security minted.` Success: "Prep pack loaded — building for tenant {tenant_id}, trusting Abstract account 111122223333." 💡 If you're typing these values by hand, you're one typo away from a failed validate later. Prefer the file.

**A2. Choose template family & integration** — Goal: pick what to deploy. Inputs: one of 6 families — `s3_sqs_role` (9 integrations: CloudTrail, GuardDuty, VPC Flow Logs, ALB, Route 53, WAF, CloudFront, S3 server access logs, generic S3), `cloudwatch_logs_api_role`, `cloudwatch_metrics_api_role`, `kinesis_role`, `sqs_role`, `s3_export_role` (destination — Abstract writes to your bucket). Validation: exactly one integration selected. Empty state (search no match): "No template matches. Check the Architecture Advisor — your source may fit the generic S3 pattern." 💡 One Abstract configuration = one SQS queue. Onboarding three sources? You'll run this lane three times — queue-per-source is the norm, not the exception.

**A3. Configure parameters** — Goal: shape the stack. Inputs: region, bucket **new vs existing** (s3_sqs family), queue name, KMS (none / SSE-S3 / customer CMK), DLQ on/off (default on), IaC flavor (CloudFormation / Terraform). Validations: bucket/queue naming rules; existing-bucket choice triggers the notification warning (below). Error (existing bucket + all-in-one template): `CloudFormation can't attach an event notification to a bucket it didn't create. Choose the role+queue template and attach the notification manually in step A6 — Launchpad gives you the exact CLI command.` Success: "Parameters set. {n} resources will be created." 💡 There is no prefix filter parameter on the integration itself — filter at the S3 notification (prefix/suffix) or with EventBridge. See the Advisor.

**A4. Generate & review IaC** — Goal: produce reviewable code. Inputs: none. Output: template/module + a plain-English permissions summary ("This role lets Abstract account 111122223333, with external ID {uuid…}, read from queue X and bucket Y. Nothing else."). Validation: template lints clean before download is enabled. Error: `Template generation failed — parameters no longer validate. Re-check step A3.` 💡 Paste the permissions summary into your change ticket — it's written for reviewers, not machines.

**A5. Deploy & capture stack outputs** — Goal: run the IaC and record what it made. Inputs: paste `aws cloudformation describe-stacks` output or `terraform output -json` (Launchpad parses role ARN, queue URL/ARN, bucket, region), or enter manually. Validations: ARN formats; region consistency; account in role ARN matches the *customer* account (not Abstract's). Errors: `Couldn't parse stack outputs. Paste the raw describe-stacks / terraform output JSON — Launchpad will pick out the fields.` / `The role ARN is in Abstract's account (111122223333). That's the trusting principal, not your role — paste the ARN from your stack outputs.` Success: "Outputs captured: role, queue, bucket." 💡 Deploy from your terminal with your own credentials — Launchpad never holds AWS keys.

**A6. Confirm event-notification wiring** — Goal: make the honest statement the Security lane depends on. Inputs: `notification_attached` checkbox; for existing buckets, Launchpad shows the manual step: `aws s3api put-bucket-notification-configuration --bucket {bucket} --notification-configuration file://notification.json` (file generated). Validation: none forced — this is self-attested. Warning copy if unchecked: "Unchecked is fine — but the Security lane will validate green and still see zero events until this is done. It will show in their checklist." 💡 New-bucket all-in-one template? The notification is already wired — check the box.

**A7. Export handoff.json** → **Handoff contract moment #2 (DevOps → Security).** Contents: `schema_version`, `tenant_vendor_account_id`, `template_family`, `integration_hint`, `role_arn`, `external_id`, `queue_url`, `queue_arn`, `bucket`, `region`, `kms_key_arn` (optional), `notification_attached`, `notes`, `created_at`. Confirm dialog: "Export handoff.json? It's semi-sensitive — it contains the external ID. Share over an approved channel and delete stray copies after onboarding." Success: "Handoff exported. DevOps is done — everything from here runs in the Security lane."

### Lane B — Security

**B1. Import handoff.json** — Goal: load DevOps output. Validations: schema version; required fields; tenant in handoff vs Phase-0 tenant. Errors: `This handoff is missing {fields}. Ask DevOps to re-export from step A7 rather than patching by hand.` / `Tenant mismatch — see the edge-case playbook (§4.6).` Banner if `notification_attached: false`: "⚠ DevOps hasn't confirmed the S3 event notification. Validate and create will still work — events won't flow until it's attached." 💡 The external ID rides in with this file; you'll never retype it.

**B2. Connect to Abstract** — same as P0.1 (reuses the session key if still valid). Success: "Connected to tenant **{tenant_name}** ({tenant_id})."

**B3. Find the integration ID** — Goal: pick the exact catalog entry. Inputs: search box over the integration catalog. Empty state: "No integrations match '{query}'. Try the family name — e.g. 's3' or 'sqs'." Success: "Selected **{integration_id}**." 💡 IDs in the `default.*` namespace are Abstract-managed; IDs prefixed with a vendor account are tenant-local copies. Prefer managed unless you know why not.

**B4. Configure** — Goal: fill the config form. Inputs: config name; queue URL, role ARN, external ID (all pre-filled from handoff, read-only by default with an "edit" unlock); `dataformat` — **json | nd | parquet | conj only. There is no csv.** Validation on name uniqueness at submit. Error (csv attempt): `CSV isn't a supported dataformat on this source. Convert to NDJSON upstream (Lambda transform) before the bucket, then use 'nd'.` 💡 Naming convention that scales: `{source}-{aws_account}-{region}` — you'll thank yourself at queue five.

**B5. Validate** — Goal: prove the role is assumable. Action: the platform performs a **real cross-account AssumeRole** with the external ID. Success: "Validation passed — Abstract assumed the role. Note what this proves: the trust policy and external ID are correct. It does **not** prove S3 events are reaching the queue — that's step B7." Error: see edge-case playbook §4.1. 💡 'Validated but zero events' is a real state, not a contradiction. The wiring check comes last for a reason.

**B6. Create** — Goal: create the configuration. **Confirm gate (must show tenant prominently):**
> **Create in tenant {tenant_id}?**
> You are about to create **{config_name}** ({integration_id}) in **{tenant_name} — {tenant_id}**. This writes to the customer tenant. Queue: {queue_url}.
> [Cancel] [Create in {tenant_id}]
Success toast: "Configuration created and active." Errors: §4.3 (extra field 400), §4.4 (name exists). 💡 Read the tenant ID out loud. Wrong-tenant creates are the most expensive mistake in this flow.

**B7. Verify events** — Goal: prove end-to-end flow. Action: Launchpad polls execution logs / event counts (auto-refresh, 15 min timer). States — **flowing**: "Events are arriving. {n} events in the last poll. Onboarding complete!" (the one allowed exclamation mark); **queue empty** (`0 messages`): "The queue is empty — nothing has arrived from AWS. Usually the notification isn't attached (check the handoff's notification_attached flag) or no objects have landed yet. Ask DevOps to drop a test object."; **messages but no events** (`N messages, 0 events`): "Messages are arriving but produce no events — objects are empty or unparseable. Check dataformat ({dataformat}) against the actual object contents. CSV? It needs an upstream transform." 💡 Ask DevOps for one test upload — one object ends the guessing.

**B8. Clean up** — Goal: close the loop. Checklist: revoke the onboarding API key ("This key inherited all your permissions — revoke it now that the work is done."); delete stray handoff.json copies; record the config ID. Success: "Onboarding closed out."

---

## 2. Microcopy pack

**Screen titles / step labels**
| Surface | Copy |
|---|---|
| App title | Abstract AWS Launchpad |
| Lane A title / steps | DevOps — build the AWS side · 1 Import prep pack · 2 Choose template · 3 Configure · 4 Review IaC · 5 Deploy & capture outputs · 6 Confirm notification · 7 Export handoff |
| Lane B title / steps | Security — connect it to Abstract · 0 Prep (external ID + account) · 1 Import handoff · 2 Connect · 3 Find integration · 4 Configure · 5 Validate · 6 Create · 7 Verify events · 8 Clean up |
| Advisor title | Architecture Advisor — S3 event routing |

**Buttons**: Connect · Fetch account ID · Mint external ID · Regenerate · Export prep pack · Import prep pack · Generate templates · Download CloudFormation · Download Terraform · Copy CLI · Parse outputs · Export handoff.json · Import handoff.json · Search catalog · Validate role · Create in {tenant_id} · Check for events · Recheck · Revoke key · Done

**Empty states**
| Where | Copy |
|---|---|
| Lane B, no handoff | No handoff yet. Import handoff.json from DevOps — or start Phase 0 if this onboarding hasn't begun. |
| Catalog search | No integrations match '{query}'. Try the family name — e.g. 's3' or 'sqs'. |
| Event verify, first poll | No data yet. First events typically appear within minutes of an object landing in the bucket. |
| Advisor, no selection | Pick your situation on the left — number of sources, existing consumers, encryption — and the Advisor recommends a routing pattern. |

**Tooltips**
| Term | Copy |
|---|---|
| External ID | Customer-generated UUID that Abstract must present when assuming your role. Prevents confused-deputy access. Security mints it; DevOps bakes it into the trust policy. |
| Abstract AWS account | The per-tenant Abstract account that assumes your role. Fetched live from the platform — different for every tenant. |
| notification_attached | DevOps' attestation that the S3 → SQS event notification exists. Validate can pass without it; events can't flow without it. |
| dataformat | How Abstract parses objects: json, nd (newline-delimited), parquet, or conj. No csv — transform upstream. |
| days_to_expire | Key lifetime in days. Keys have no scopes, so short-lived keys are the control. |

**Confirmation dialogs** — create gate: see B6 (tenant ID in title and button). Export prep pack: P0.4. Export handoff: A7. Revoke key: "Revoke API key {key_name}? Anything still using it stops working immediately." Regenerate external ID: "Regenerate? If a prep pack was already exported, it becomes stale — re-export and tell DevOps."

**Toasts** — success: "Connected to {tenant_name}." · "Prep pack exported." · "Templates generated." · "Outputs captured." · "Handoff exported." · "Validation passed — role assumed." · "Configuration created and active." · "Events are arriving. Onboarding complete!" — failure: "Validation failed — see details." · "Create failed — the platform returned {code}." · "Couldn't parse that file." (Failure toasts always link to the full error panel.)

---

## 3. Guidance sidebar — "what's happening under the hood"

- **P0.2 (account fetch):** Abstract provisions a dedicated AWS account per tenant to hold the assume-role principal. Launchpad calls the platform's launch-url API with your key and reads the account ID out of the response. Hard-coding an account ID from another onboarding will validate against the wrong principal and fail.
- **P0.3 (external ID):** The external ID is AWS's confused-deputy defense: the trust policy admits Abstract's account only when the AssumeRole call carries this exact string. [AWS: external ID](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-user_externalid.html)
- **A3–A4 (templates):** The role trusts exactly one principal (Abstract's per-tenant account) conditioned on the external ID, and grants least-privilege read on the queue and bucket. The S3 → SQS path also needs a queue policy letting the S3 service principal send messages. [S3 notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html) · [Granting S3 → SQS permission](https://docs.aws.amazon.com/AmazonS3/latest/userguide/grant-destinations-permissions-to-s3.html) · [SQS policies](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-basic-examples-of-sqs-policies.html)
- **A6 (notification):** CloudFormation only manages notifications on buckets it owns (`AWS::S3::Bucket.NotificationConfiguration` is a bucket property, not a standalone resource) — pre-existing buckets need `put-bucket-notification-configuration`, which **replaces** the whole config: merge with any existing rules first. [CFN NotificationConfiguration](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-properties-s3-bucket-notificationconfig.html) · [Filtering rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-filtering.html)
- **B5 (validate):** The platform performs a live STS AssumeRole from Abstract's per-tenant account using your role ARN + external ID. Pass means the trust chain works end to end. It reads nothing from the queue, so notification wiring is untested by design. [STS AssumeRole](https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRole.html)
- **B6 (create):** Create registers the config against the tenant selected by your API key's vendor-account header; the platform starts polling the queue with the assumed role. One config per queue — two configs on one queue compete for messages and each sees partial data.
- **B7 (verify):** S3 emits a notification per object; SQS holds it; Abstract's poller receives, fetches the object, and parses it per dataformat. "0 messages" means the AWS side is silent; "N messages, 0 events" means objects arrive but don't parse.
- **Advisor — KMS:** With a customer CMK on the queue, the S3 service principal needs `kms:GenerateDataKey`/`kms:Decrypt` in the **key policy**, and Abstract's role needs `kms:Decrypt` for the queue key and any bucket key. [KMS key policies](https://docs.aws.amazon.com/kms/latest/developerguide/key-policies.html) · [SQS SSE](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-key-management.html)
- **Advisor — patterns:** [SNS fan-out](https://docs.aws.amazon.com/sns/latest/dg/sns-sqs-as-subscriber.html) · [S3 → EventBridge](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventBridge.html) · [Input transformer](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-transform-target-input.html) · [DLQs](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)
- **Abstract docs** (label everywhere): "Abstract docs — login required: https://docs.abstractsecurity.app"

### Architecture Advisor pattern cards
1. **Direct S3 → SQS, queue-per-source (default).** "One bucket or prefix, one queue, one Abstract config. Simplest to reason about, simplest to debug. Choose this unless a card below names your constraint."
2. **SNS fan-out.** "Another consumer already owns the bucket notification, or several systems need the same events. S3 → SNS topic → one SQS queue per consumer. Abstract still gets a dedicated queue — the one-config-one-queue rule is untouched."
3. **EventBridge + input transformer.** "Bucket notifications are contended, or you need rule-based filtering S3 can't express. Enable EventBridge on the bucket, write a rule, and use an input transformer to reshape the event to the S3-notification shape the integration expects — support is per-integration, so verify before committing."
4. **DLQs.** "Attach a dead-letter queue to every source queue (maxReceiveCount ~5). Poison messages surface instead of cycling invisibly."
5. **Filtering.** "The integration has no prefix parameter. Filter at the notification (prefix/suffix — overlapping prefix rules on one bucket are rejected by S3) or with an EventBridge rule."
6. **KMS.** "Customer CMKs fail in two distinct places: S3 → queue (publish, fails silently) and Abstract → object/queue (decrypt, fails loudly in execution logs). Grant both sides in the key policy — see the sidebar."

---

## 4. Edge-case playbook

**4.1 AssumeRole denied (validate fails)** — Copy: `Validation failed — AWS denied sts:AssumeRole on {role_arn}. Three usual causes, in order: (1) the trust policy doesn't name Abstract account 111122223333 — the ID is per-tenant, so a value copied from elsewhere fails here; (2) the external ID in the trust policy doesn't exactly match the one Security minted ({uuid_first8}…); (3) the role was deployed to a different account or was just created — IAM can take a minute to propagate. Fix in AWS, then validate again. Nothing needs re-importing.`

**4.2 KMS decrypt denied** — Two flavors, called out separately. *Loud:* `Execution logs show KMS AccessDenied. Abstract's role can assume fine but can't decrypt — grant it kms:Decrypt on the queue's key and the bucket's key, in the key policy (an IAM policy alone isn't enough for a CMK).` *Silent (the nuance):* `Validate passed, the queue stays empty, and no error appears anywhere — this is the signature of S3 failing to publish to a CMK-encrypted queue. The failure happens before the queue, so neither Abstract nor the queue sees it. Grant the S3 service principal kms:GenerateDataKey and kms:Decrypt in the queue key's policy, then drop a test object.`

**4.3 Extra-field 400 on create** — Copy: `The platform rejected the request (400): unknown parameter(s) {fields}. This integration's schema doesn't include them — notably, there is no prefix filter parameter; filter at the S3 notification or with EventBridge instead. Launchpad has removed the fields — retry create.`

**4.4 Config name already exists** — Copy: `A configuration named "{name}" already exists in this tenant. Names are unique per tenant. Rename — the {source}-{aws_account}-{region} convention avoids collisions — or, if this is a re-run of a failed onboarding, review the existing config before creating a duplicate pointed at the same queue (never run two configs on one queue).`

**4.5 Zero events after create** — Decision-tree copy: `Validated and created, but no events. Work down: (1) handoff says notification_attached: false → attach it (existing buckets need the CLI step, and remember put-bucket-notification-configuration replaces the existing config); (2) '0 messages' in execution logs → AWS-side silence: no objects landed yet, notification filter excludes them, or KMS is blocking S3 silently (§4.2); (3) 'N messages, 0 events' → objects arrive but don't parse: dataformat mismatch — CSV needs an upstream transform, gzip and format must match what the source actually writes. One test object distinguishes (2) from (3) in a minute.`

**4.6 Wrong tenant** — Detected at B1/B6. Copy: `Tenant mismatch. Your API key resolves to {actual_tenant}, but this handoff was prepared for {expected_tenant}. Creating here would register the integration in the wrong customer's tenant — and validation would fail anyway, because the Abstract AWS account differs per tenant. Reconnect with a key for {expected_tenant}, or restart Phase 0 if {actual_tenant} is really the target.` The B6 confirm gate is the last line of defense: tenant ID appears in the dialog title *and* on the button.

---

## 5. Acceptance checklist (ship gate)

**Flow integrity**
1. Phase 0 is unreachable-skippable: Lane A refuses to generate templates without a valid account ID + external ID (imported or manual).
2. External ID is generated client-side as UUID v4; regeneration after prep-pack export forces a re-export warning.
3. Abstract account ID is always fetched live via the launch-url API — no hardcoded or cached-across-tenant values.
4. Prep pack and handoff.json round-trip losslessly (export → import → identical fields), with schema_version checked.
5. handoff.json export always shows the semi-sensitive warning naming the external ID.
6. Lane A existing-bucket path never offers the all-in-one template; the manual notification CLI (with generated notification.json and replace-semantics warning) is shown.
7. `notification_attached` is carried through and surfaces as a banner in B1 and as branch (1) of the zero-events tree in B7.
8. Stack-output parser accepts both `describe-stacks` JSON and `terraform output -json`; rejects a role ARN in Abstract's account with the specific error.
9. Tenant ID from Phase 0 is embedded in both packs and mismatch-checked at B1 and B6.
**Platform correctness**
10. Validate is labeled as proving AssumeRole only; the success copy explicitly says it does not prove notification wiring.
11. Create confirm gate shows tenant name + ID in the dialog title and on the confirm button; no keyboard-enter default-confirm.
12. dataformat picker offers exactly json / nd / parquet / conj; typing or importing csv triggers the upstream-transform error.
13. The config form exposes no prefix-filter field; filtering guidance routes to the Advisor.
14. Catalog search returns real integration IDs from the live catalog (no synthesized IDs); managed vs local namespace tip shown.
15. Two-configs-one-queue is blocked when detectable (same queue_url already configured in tenant) and warned in copy regardless.
16. Event verification distinguishes "0 messages" from "N messages, 0 events" and shows the matching copy.
**Security & hygiene**
17. Launchpad never stores AWS credentials; all AWS actions are copy-out CLI for the customer to run.
18. API key is held in memory only, never written to disk or logs; B8 revoke step confirms revocation via the API.
19. Short-expiry key guidance (days_to_expire) appears at every key entry point (P0.1, B2).
20. No secrets in exported files beyond the external ID; exports contain no API keys ever.
**Copy & a11y**
21. All copy sentence case; exactly one exclamation mark in the product (B7 flowing state); no other exclamations anywhere including errors.
22. Every error string names the failing thing and the next action; no bare "something went wrong".
23. All AWS doc links resolve (CI link check); Abstract docs links carry the "login required" label.
24. Advisor cards render standalone (linkable) so support can deep-link a pattern.
25. Edge-case copy for §4.1–4.6 is reachable from the corresponding error states, not only from documentation.
