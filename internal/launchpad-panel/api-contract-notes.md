# Abstract AWS Launchpad — api-contract.json provenance notes

Generated 2026-07-27. Source keys used in the JSON: **(P)** Postman collection · **(M)** live abstract-api
MCP catalog · **(T)** shipped toolkit `abstract_onboard.py` · **(L)** integrations-lab bin scripts ·
**(G)** ground truth verified live 2026-07-23/25 (task-supplied, treated as authoritative).

## What was verified, and where

### (P) Postman collection — parsed programmatically (412 requests, 45 folders)
`/Users/mherbert/Documents/GitHub/Abstracts APIPhany/collections/abstract-security.full.postman_collection.json`
- **Auth**: `POST /v2/auth/login` (body `{email}`) → `POST /v2/auth/verify-code` (body `{code}`) →
  `GET /v2/auth/token` (returns `{access_token}`); `GET /v2/auth/` = verify (returns user + current_organization).
- **API keys**: `POST /v1/api-keys/` body `{name (req), days_to_expire (opt, default 90)}`, response includes
  one-time `key_value`; `GET /v1/api-keys/` (paginated, sortable); `DELETE /v1/api-keys/:key_id` (204).
  Confirmed NO scope field in the create body.
- **Integrations list/search**: `GET /v1/integrations/` with query `name, description, mode, type, category,
  author, page_number, page_size, created_at__gte/lte, initial_version_created_at__gte/lte`. There is **no
  separate search path** — filtering on this endpoint IS search. `GET /v2/integrations/versions/?prefixes=`
  (1–100 comma-separated prefixes) for version resolution. `GET /v1/integrations/:id` for detail.
- **Configurations**: `POST /v2/configurations/` and `POST /v2/configurations/validate` are **formdata** in the
  collection (matches G: multipart, JSON→422). Full form-field lists captured verbatim (create adds
  `interval, active, store_raw_event, store_parsed_event, forwarder_id, fleet_id, device_metadata`; validate adds
  `operation_type ∈ {create, update}`). `GET /v2/configurations/` query params captured. Delete is **v1-only**:
  `DELETE /v1/configurations/:id` (the `vendor_account_id` query is flagged deprecated where the
  `X-AS-Vendor-Account-ID` header is present). `PATCH /v2/configurations/:id` exists for updates.
- **Execution logs**: `GET /v2/configurations/:configuration_id/execution-logs` — `start_time/end_time`
  (ISO 8601, defaults last hour), `page_size` max 500; items carry presigned `download_url` + `expires_at`.
- **launch-url**: `POST /v1/integrations/permissions/aws/launch-url?download_template=` with JSON body
  `{region (req), s3_bucket, sqs_queue_arn, stack_name, external_id, kms_key_arn, stream_name, template_name,
  log_group_name}`; documented response `{launch_url}`.
- v3 exists: `POST /v3/configurations/validate` + `POST /v3/configurations/` (forwarder-fleet task variant).
  Noted in the contract but v2 multipart is the verified AWS-source path.

### (M) Live abstract-api MCP (2026-07-27) — read-only `search_actions`
Confirmed the exact same methods/paths/query-params for: launch-url, v1/v2/v3 validate+create, v1/v2 config
lists, api-keys create/delete, integrations list/get/versions/export. No discrepancies vs (P) — expected, the
411-action catalog is generated from the same collection, so this is consistency confirmation, not independent
verification.

### (T) Toolkit `abstract_onboard.py` (yum-s3-interim/scripts)
- Catalog of 13 AWS integrations + family mapping (mirrored into `catalog[]`).
- CFN templates per family → `iamActions`, `cfnParameters`, and the CFN OutputKey→Abstract-param map
  (`RoleArn/Abstract*IntegrationRoleArn→role_arn`, `ExternalIdOut→external_id`, `QueueUrl→sqs_url`,
  `QueueArn→sqs_queue_arn`, `BucketName→s3_bucket`).
- Create engine: multipart encoding, `parameters` as JSON-encoded string, assume_role requires
  `region+external_id+role_arn`, access_key requires `region+aws_access_key_id+aws_secret_access_key`;
  `stack_name` defaulted; `dataformat/json_key` are generic-S3-source-only; validate→create→poll-logs flow.
- CloudFormation cannot attach a notification to a pre-existing bucket → `notification_attached` handoff field.

### (L) integrations-lab bin scripts
- `list-integrations.sh`: `GET /v1/integrations/`, `GET /v1/configurations/` in real use.
- `execution-logs.sh`: `GET /v2/configurations/{id}/execution-logs` in real use.
- `export-integration.sh`: `GET /v1/integrations/export/{id}` returns **binary tar.xz** — never pipe through
  command substitution. `validate-config.sh`: tries v3 then v2 validate. `patch-config.sh`: PATCH v2 requires
  `active` on every call.

### (G) Ground truth carried through as-is (live-verified 2026-07-23/25, upstream of this session)
- Multipart-or-422 on v2 create/validate; validate performs a **real sts:AssumeRole**.
- `template_name` enum {s3_sqs_role, kinesis_role, cloudwatch_logs_api_role, cloudwatch_metrics_api_role,
  s3_export_role, sqs_role}; `download_template=true` returns raw CFN YAML whose
  `Parameters.AbstractAWSAccountId.Default` = the **per-tenant** Abstract AWS account.
- `default.aws_s3_sqs_source.1_2_0` rejects `template_name` (400 Extra fields); `dataformat` has **no csv**.
- No managed SecurityHub / AWS Config.

## Discrepancies found
1. **`template_name` enum is NOT in the Postman collection** (0 occurrences of any enum value; the field is
   documented optional with no values). Only the live check (G) establishes the enum and that it is required
   with `download_template=true`. The collection under-documents this endpoint.
2. **`configDelete` query `vendor_account_id`** is marked `[required]` in the collection yet its own deprecation
   note says it is ignored when the tenant header is present. Contract follows the header-wins behavior.
3. **v1 vs v2 config list**: lab scripts still use v1 (`vendor_account_ids` query); v2 is the paginated/filterable
   one. Contract standardizes on v2, notes v1.

## UNVERIFIED (clearly labeled in the JSON too)
- **s3_export_role family internals**: no destination integration id, IAM action list, or CFN parameters exist in
  any mined source. Contract ships it empty with a runtime-resolution recipe (fetch template live + list
  `type=["Event Destination"]` integrations). Do not assume `s3:PutObject` — inference only.
- **`default.aws_bedrock` exact id/version** — from the ground-truth toolkit note only; resolve via
  `GET /v2/integrations/versions/?prefixes=default.aws_bedrock`.
- **`acceptsTemplateName` for the 8 non-generic s3sqs connectors** — only aws_s3_sqs_source's rejection is
  live-verified; others are `null` (unknown).
- **Official launch-url CFN YAML contents** beyond `AbstractAWSAccountId.Default` — family `cfnParameters`
  mirror the toolkit templates, not a parsed official template per family.
- Catalog **versions are toolkit-pinned as of 2026-07-25** — Launchpad must resolve latest at runtime.
