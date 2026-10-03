# Finding — the platform's AWS quick-create link is broken (Abstract-side bug)

**Reported:** 2026-07-28 · **Severity:** high (customer-facing, blocks the "easy path")
**Status:** root cause identified from the failing URL; needs one-line confirmation from whoever owns
the launch-url endpoint.

## What happened

Opening the quick-create link returned by
`POST /v1/integrations/permissions/aws/launch-url` (with `download_template` false/absent) lands on
the CloudFormation console, which then fails:

```
User: arn:aws:sts::710271909689:assumed-role/AWSReservedSSO_Abstract-SE-Admin_.../mherbert@abstract.security
is not authorized to perform: s3:GetObject on resource:
"arn:aws:s3:::saas-cfn-temaples-prod1/abstract_integration_role.yaml"
because no resource-based policy allows the s3:GetObject action
```

## Root cause: the presigned URL is not percent-encoded before being embedded

The link is built as:

```
https://console.aws.amazon.com/cloudformation/home?region=…#/stacks/create/review?templateURL=<PRESIGNED_S3_URL>
```

and the presigned S3 URL itself contains query parameters:

```
…/abstract_integration_role.yaml?AWSAccessKeyId=ASIA…&Signature=f2sv…&x-amz-security-token=IQo…&Expires=1785214273
```

Because that inner URL is interpolated **raw**, its `&`-separated parameters are parsed as parameters
of the *console* URL, not of the S3 URL. The console therefore receives:

| Parameter the console parses | Value |
|---|---|
| `templateURL` | `https://saas-cfn-temaples-prod1.s3.amazonaws.com/abstract_integration_role.yaml?AWSAccessKeyId=ASIA…` ← **truncated at the first `&`** |
| `Signature` | *(orphaned — treated as a console parameter)* |
| `x-amz-security-token` | *(orphaned)* |
| `Expires` | *(orphaned)* |

With the signature stripped off, the console fetches the object **as the signed-in user** instead of
via the presigned credentials — which is exactly what the error shows: it names the user's SSO role,
not an anonymous principal. Since the bucket has no resource policy granting that role, it 403s.

**The presigned URL had not expired.** `Expires=1785214273` is ~26 Aug 2026; the failure occurred
2026-07-27. Expiry is not the cause, and neither is the user's permissions — no Abstract customer
will have `s3:GetObject` on Abstract's internal template bucket, which is the point of presigning it.

## Fixes, in preference order

1. **Percent-encode the presigned URL** before interpolating it into `templateURL=`
   (`urllib.parse.quote(url, safe="")`). One line, preserves the current design.
2. **Better: stop presigning.** These are public IaC templates, not secrets. Serve them from a
   publicly-readable bucket (or CloudFront) at a stable, versioned URL such as
   `https://<cdn>/templates/v1/abstract_integration_role.yaml`. That removes the encoding trap, the
   expiry window, and the STS-token churn in the URL — and it is what Datadog, CrowdStrike and the
   other vendors with a working quick-create button do. A stable URL is also cacheable and
   linkable from docs.
3. Either way, add an end-to-end test that actually opens the generated link and asserts the console
   reaches the template, rather than asserting the endpoint returned a 200.

## Cosmetic, but customer-visible

The bucket is named **`saas-cfn-temaples-prod1`** — "temaples" is a typo for "templates", and it
appears in a URL customers are asked to click. Worth correcting when the bucket is re-pointed for
fix #2 above (renaming a bucket is a migration, so fold it into that work rather than doing it alone).

## What the Launchpad does about it

The quick-create link is a convenience path, not the primary one — the Launchpad generates its own
templates and never depends on Abstract's hosted copy. Changes made in response to this finding:

- The Security lane's "Get official quick-create link" action now warns that the hosted link is
  known-broken for some SSO roles, and offers the locally-generated template as the reliable path.
- The Launchpad percent-encodes any URL it is handed before rendering it as a link, so it will not
  reproduce the same class of bug if it ever builds such a link itself.
