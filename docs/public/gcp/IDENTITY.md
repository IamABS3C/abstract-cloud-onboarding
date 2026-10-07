# Identity logs

Which Google Cloud and Google Workspace sign-in and credential events Abstract can collect, where
each one lives, and what has to be switched on. Identity is where most investigations start, and
it is where the most common gaps are.

Ask what the customer means first. "Identity logs" can mean four different things, and each comes
from a different place.

---

## Where each identity event lives

| You want to see | Service in the log | Log stream | Collected with |
|---|---|---|---|
| Console and `gcloud` sign-ins, IAM changes, service account and key creation | Many, such as `iam.googleapis.com` | Admin Activity (`activity`) | Any audit-log sink. Always on |
| Service account impersonation and token minting | `iamcredentials.googleapis.com` | Data Access (`data_access`) | An audit-log sink with `identity_access`, after you turn Data Access on for that service |
| Workload Identity Federation token exchange | `sts.googleapis.com` | Data Access (`data_access`) | The same |
| Access denied by a security policy | Many | Policy denied (`policy`) | An audit-log sink with `policy_denied` |
| Workspace user sign-ins, MFA challenges, suspicious login flags | Workspace `login` application | Admin SDK Reports API | The Google Workspace integration. See [Google Workspace](WORKSPACE.md) |

Two of these are easy to miss. Service account impersonation and Workload Identity Federation
leave no trace in Admin Activity. They only appear in Data Access, which is off by default. An
organization that collects Admin Activity alone cannot see an attacker moving between service
accounts with `roles/iam.serviceAccountTokenCreator`.

Workspace sign-ins are collected through the Reports API, not a log sink. Google also offers an
option to share Workspace audit logs with Cloud Logging, and the `identity_access` filter would
match those entries if it is on. This repo has not verified that option end to end, so rely on the
Reports API path for Workspace.

---

## Turn on what is off

Admin Activity needs nothing. For impersonation and federation events, turn on Data Access for
those two services only.

With the guided script, run step 6:

```bash
./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 6
```

With Terraform, use [gcp-foundation-data-access-audit-logs](../../templates/gcp/gcp-foundation-data-access-audit-logs/README.md):

```hcl
scope     = "organization"
org_id    = "123456789012"
log_types = ["ADMIN_READ", "DATA_WRITE", "DATA_READ"]
services  = ["iamcredentials.googleapis.com", "sts.googleapis.com", "login.googleapis.com"]
```

Naming the services keeps volume small. Leaving the list empty means every service, which is the
expensive choice and needs an explicit acknowledgement.

There are two switches, and you need both. Turning Data Access on at the source makes Google write
the logs. The sink filter then has to include them. In the audit-log templates, add the
`identity_access` category to `log_categories`. It matches Data Access entries for
`iamcredentials`, `sts`, `login` and Identity-Aware Proxy, and nothing else. A filter that names
Data Access before it is on matches nothing and raises no error. See [Filters](FILTERS.md).

Audit settings are set per service and replace what is there for that service. Run
`tools/gcp-guided-setup/preflight.sh` first to see what is already enabled. Do not edit the
organization policy by hand to add them. If you must, change one binding at a time and keep a copy
of the policy you started from.

Cost: `iamcredentials` and `sts` are small next to BigQuery or Cloud Storage reads. Measure for seven
days before widening.

---

## What the events look like

Impersonation. The `serviceAccountDelegationInfo` list keeps each hop, in order, so a chain from a
user through two service accounts is visible:

```json
{
  "protoPayload": {
    "serviceName": "iamcredentials.googleapis.com",
    "methodName": "GenerateAccessToken",
    "resourceName": "projects/-/serviceAccounts/deployer@acme-prod.iam.gserviceaccount.com",
    "authenticationInfo": {
      "principalEmail": "user@example.com",
      "serviceAccountDelegationInfo": [
        { "firstPartyPrincipal": { "principalEmail": "user@example.com" } }
      ]
    },
    "requestMetadata": { "callerIp": "203.0.113.15" }
  }
}
```

The methods to know are `GenerateAccessToken`, `GenerateIdToken`, `SignBlob` and `SignJwt`.

Workload Identity Federation. A token exchange shows the pool, the provider and the federated
subject:

```json
{
  "protoPayload": {
    "serviceName": "sts.googleapis.com",
    "methodName": "google.identity.sts.v1.SecurityTokenService.ExchangeToken",
    "resourceName": "projects/1234567890/locations/global/workloadIdentityPools/ci-pool/providers/ci-provider",
    "authenticationInfo": {
      "principalSubject": "//iam.googleapis.com/projects/1234567890/locations/global/workloadIdentityPools/ci-pool/subject/repo:acme/service:ref:refs/heads/main"
    },
    "requestMetadata": { "callerIp": "198.51.100.10" }
  }
}
```

Static service account keys. When a call is made with a downloaded key,
`authenticationInfo.serviceAccountKeyName` holds the key's resource path. When it is made through
the metadata server, impersonation or federation, that field is absent. A key used from an address
you do not recognise is the strongest sign of a leaked key.

Workspace sign-ins arrive from the Reports API in a different shape. The methods you will see in
the `login` application include successful and failed logins, logouts and suspicious-login flags,
with the challenge method and its result for 2-step verification.

---

## What to alert on

These are starting points. Test each against your own data before relying on it.

| Signal | Where it shows | Why it matters |
|---|---|---|
| New service account key | `CreateServiceAccountKey` in Admin Activity | A key is a long-lived credential and a common backdoor |
| Key deleted | `DeleteServiceAccountKey` | Evidence removal |
| Owner, editor or token creator granted | `SetIamPolicy` in Admin Activity | Privilege escalation |
| Impersonation by a principal that never did it before | `GenerateAccessToken` in Data Access | Lateral movement |
| Federation from an unexpected repository or branch | `ExchangeToken` subject | Supply chain compromise |
| Key used from outside your address ranges | `serviceAccountKeyName` with `callerIp` | Leaked key |
| Repeated login failures, or repeated failed challenges | Workspace `login` application | Password guessing or MFA fatigue |
| A sink deleted or its filter changed | `DeleteSink`, `UpdateSink` in Admin Activity | Someone is blinding you. Alert on this at every scope |

Write the alert in Abstract against fields you have confirmed exist on your tenant. A field name
that does not exist matches nothing and does not warn you.

---

## Check that it works

Make an impersonation call on purpose and look for it on a probe subscription. This needs Data
Access on for `iamcredentials.googleapis.com` and a sink whose filter includes it.

```bash
export LOG_PROJECT=acme-security-logging
TEST_SA=probe-identity@${LOG_PROJECT}.iam.gserviceaccount.com
ME=$(gcloud config get-value account)

gcloud iam service-accounts create probe-identity --project=$LOG_PROJECT
gcloud iam service-accounts add-iam-policy-binding "$TEST_SA" --project=$LOG_PROJECT \
  --member="user:$ME" --role="roles/iam.serviceAccountTokenCreator"

PROBE=abstract-probe-$(date +%s)
gcloud pubsub subscriptions create "$PROBE" --topic=abstract-audit-logs \
  --project=$LOG_PROJECT --expiration-period=1d --message-retention-duration=10m

gcloud auth print-access-token --impersonate-service-account="$TEST_SA" >/dev/null
sleep 180
gcloud pubsub subscriptions pull "$PROBE" --project=$LOG_PROJECT --limit=10 --format=json \
  | grep -c "GenerateAccessToken"

gcloud pubsub subscriptions delete "$PROBE" --project=$LOG_PROJECT --quiet
gcloud iam service-accounts delete "$TEST_SA" --project=$LOG_PROJECT --quiet
```

A count above zero means the identity path works. Zero means the same as any quiet feed: it is a
claim to prove, not a result. Work through [Troubleshooting](TROUBLESHOOTING.md). The probe reads
a subscription of its own and never touches the one Abstract reads.

---

## Related

- [Google Workspace](WORKSPACE.md): the Reports API path for sign-ins
- [Filters](FILTERS.md): categories, Data Access scoping and cost
- [Permissions](PERMISSIONS.md): who needs which role
- [The data flow](DATAFLOW.md): how each path reaches Abstract
