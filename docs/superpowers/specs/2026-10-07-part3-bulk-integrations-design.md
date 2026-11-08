# Part 3: create the Abstract integrations from what was deployed

Status: draft for review, 2026-10-07.

## The problem

The guides end with the same manual step on every cloud: copy the deployed stack's outputs into
the Abstract console, one integration at a time. With one source that is fine. With the
multi-source master (up to ten sources), a StackSet across an organizational unit (one integration
per account), or an Azure estate with one hub per source, it is a long session of copying ARNs,
queue URLs and connection strings by hand. Every copy is a chance to paste the wrong value, and the
console mints a new AWS External ID on each pass, so a second integration can silently stop
matching the role that was deployed.

## What it does

One command reads what was deployed, works out every Abstract integration it needs, checks each
one against the platform, and creates them only after you confirm:

```
python -m tools.templates integrate --env QA --from aws:stack/abstract-cloudtrail --dry-run
python -m tools.templates integrate --env QA --from aws:stack/abstract-cloudtrail
```

1. **Read the deployment.** `--from` names where the outputs live:
   - `aws:stack/<name>[@region]`: `describe-stacks` outputs, and for a master stack, every nested
     stack's outputs;
   - `aws:stackset/<name>`: one set of outputs per stack instance (one integration per account);
   - `azure:deployment/<rg>/<name>` or `azure:mg-deployment/<mg>/<name>`: deployment outputs;
   - `tf:<folder>`: `terraform output -json` (GCP, and the AWS existing-bucket template).
2. **Map outputs to integration parameters** through the template's `abstract:` block in
   `template.yml`. Today the block names only the integration. Part 3 adds
   `parameters_from_outputs` (the spec of 2026-10-02 already shows its shape), so the mapping is
   data next to the template, checked by the template gate, and never code per cloud.
3. **Resolve the integration version** with `GET /v2/integrations/versions/?prefixes=…` and take
   `is_latest`.
4. **Validate each one** with `POST /v2/configurations/validate`. It does the real work (an AWS
   AssumeRole, an Event Hub connect, a Pub/Sub subscriber check) and creates nothing.
5. **Show a plan**: one line per integration with its name, integration id, the non-secret values,
   and the validation result. Nothing is created in `--dry-run`, or when any validation fails.
6. **Create** with `POST /v2/configurations/` after a typed confirmation that names the tenant,
   the same rule `patch-config.sh` uses for production tenants.
7. **Skip what exists.** A configuration already reading the same queue, subscription or hub is
   reported and left alone. Two readers on one SQS queue each get a random part of the files, so a
   duplicate is worse than a gap.

## Secrets

- The Abstract API key comes from the keychain profile, as the `abstract-api` MCP does. It is never
  printed, logged or written to a file.
- Secrets the integration needs but no stack outputs (an Event Hub or storage connection string, a
  Google service-account key file) are read from a file path or an environment variable you name,
  and sent only in the validate and create requests. The plan shows `<from file …>`, never the
  value.
- AWS: the External ID is minted once by the command (or taken from `--external-id`), passed to the
  stack before it is deployed, and reused for every integration that stack feeds. Measured
  2026-10-07: one External ID shared by two roles, each role assumed with it, a wrong one refused.

## Where it runs

A local command first, in this repo, next to the templates and the guides. Not in the app: the app
never holds an Abstract API key, and a browser should never carry one. If customers need it later,
the same mapping can drive a guided page that prints the exact values to paste, with no key at all.

## Testing

- **Unit:** the mapping for every template with an `abstract:` block, from captured real outputs
  (never hand-written fixtures). The gate fails a template whose `parameters_from_outputs` names an
  output the template does not declare.
- **Live:** QA1 for Azure and Google Cloud; acme for AWS, because QA1's validator cannot assume AWS
  roles at all ("Unable to locate credentials", measured 2026-10-07).
- **Dry run before every create**, and an end-to-end check that counts stored events for each new
  integration before calling it done.

## Decisions needed

1. **AWS test tenant: decided 2026-10-07, acme.** QA1 cannot validate AWS roles, and the owner
   approved acme (`<acme-tenant-id>`, Abstract principal account `027053844615`) for AWS tests. Azure and
   Google Cloud stay on QA1. Every test configuration is deleted afterwards.
2. **First scope.** Recommended: AWS multi-source master and StackSet first (that is where hand
   copying hurts most), then Azure hubs, then Google Cloud.
3. **Tenants it may write to.** Recommended: only profiles whose `write_scope` is `request-write`,
   with the typed tenant confirmation on every production tenant.

## Out of scope

Parsers, rules and detections; anything the console does after an integration exists; deleting
integrations (clean-up stays a manual step, as each guide says).
