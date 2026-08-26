# SOC Review — Azure Event Hub Feed: What It Actually Buys a Detection Team

status: complete

- **Author:** SOC / Detection Engineering lead review
- **Date:** 2026-08-25
- **Scope:** Azure logs reaching Abstract Security via Azure Event Hub, parsed into ACS (Abstract Common Schema — ECS-like; **not** OCSF).
- **Grounded in:** live `GET /v1/integrations/` changelogs for `default.azure_eventhub.0_7_1`, `default.microsoft_defender_xdr_eventhub.1_0_1`, `default.microsoft_graph_api.1_5_4`; live ACS field roster from `GET /v1/acs/field-selection`.

## 0. Grounding — what Abstract actually parses

Two integrations carry Azure telemetry over Event Hub, and a third — which most teams assume is Event Hub — is not.

| Integration | Version | Type | What it collects |
|---|---|---|---|
| `default.azure_eventhub` | **0.7.1** (2026-07-23) | Event Source | "Azure EventHub Integration to retrieve ActivityLogs" — in practice Activity Log **and** Azure resource/diagnostic logs (Key Vault audit, VPN/P2S, WAF, AppInsights) |
| `default.microsoft_defender_xdr_eventhub` | **1.0.1** (2026-07-17) | Event Source (`host`, `threat`) | Defender XDR Advanced Hunting telemetry via the Streaming API — endpoint, email, identity, app, alerts, CloudAppEvents |
| `default.microsoft_graph_api` | **1.5.4** (2026-08-17) | Event Source (API poll — **not** Event Hub) | Entra `signins`, `directory_audits`, `risk_detections`, `risky_users`, `provisioning`, `device_management`, `alerts`, `incidents`, `secure_scores`, Identity Model population |

`default.microsoft_entra_id.1_0_0` is explicitly **deprecated**: *"This is a deprecated integration and should no longer be used. Please use the Graph API integration instead."*

### 0.1 The architectural fact that shapes everything below

**Abstract's deepest Entra parsing lives on the Graph API poll, not on Event Hub.** The evidence:

- `azure_eventhub` 0.4.1 (2026-03-16) adds *"Support for parsing of AppInsights and ManagedIdentitySignIn logs"* and *"Support for parsing Service Principal SignIn logs"* — the two **non-human** sign-in categories, and only those.
- Every interactive-identity capability appears on the Graph path instead. `microsoft_graph_api` 1.5.4: *"Sign-in events now report multi-factor authentication as satisfied when it actually was, instead of always showing it as not used"* and *"Risk detection events now record the country and region of the sign-in location in the expected fields, matching sign-in events."*
- 1.5.3 adds *"Set a stable dataset name per Graph event type so detections can target a specific source"* — a per-source dataset contract that the Event Hub path's changelog never claims.

**Calibration:** this is changelog evidence, not a proven gap. Absence from a changelog is not absence of support. If you route Entra `SignInLogs` through a diagnostic setting into Event Hub, spot-check on a live tenant whether the events land parsed (check `product`, `event.category`, and whether `user.mfa` / `source.geo.*` populate) before declaring the category unsupported. **The safe design is: Entra identity via Graph API, Azure control plane + resource logs via Event Hub, Defender XDR via its own Event Hub integration.**

### 0.2 Verified ACS field landing (positive control)

Field names below are taken from `GET /v1/acs/field-selection` (the authoritative ACS roster) and from a **deployed** Azure Event Hub parser pack read off disk, not inferred. The critical ones:

| Azure Event Hub raw field | ACS field it lands in |
|---|---|
| `operationName` | **`action`** (flat, BASE) — *not* `event.code`, *not* `event.action` |
| `callerIpAddress` (fallback `identity.claims.ipaddr`, then `ClientIP`) | `source_address`, then grok'd to `source_ipv4` |
| `resultType` / `resultSignature` | `event.outcome`, normalized (`Success` → `success`) |
| `correlationId` | `event.id` |
| `level` | `log.level` |
| `location` / `RoleLocation` | `cloud.region` (0.7.1 fix — see §4) |
| `resourceId` | `resource.id` (+ derived resource group / provider / type) |
| `identity.claims.appid` | `service.origin_id` |
| `identity.claims` emailaddress / `name` | `user.email` / `user.full_name` |
| `properties.message` | `message` |
| `category` / `category.value` | drives `product` and `event.category` (see below) |

**`event.category` is not an ECS enum on this feed.** The parser writes the raw Azure category string straight through:

```js
if (category == "Alert" || category == "Security") {
    event.Put("type", "alert");
    event.Put("event.category", "threat");
} else {
    event.Put("event.category", category);   // "Administrative", "AuditEvent", "Policy", ...
}
```

So `event.category:"Administrative"` is a legitimate and necessary detection predicate here — but it is a **dynamic text field**, and per the platform's silent-zero behaviour a `term`/`match`/`wildcard` clause against it returns **0 results without erroring**. Use `query_string` in StreamViewer v2, or `/v1/streamviewer/search` with a non-null condition.

`product` is set by the same script: `"Azure Activity Logs"` when category is `Recommendation`/`Administrative` or category.value is `Autoscale`/`Alert`/`ResourceHealth`/`Security`; **`"Azure Resource Logs"` for everything else**. `vendor` is `"Microsoft"`. That `product` split is the cleanest routing key you have for Activity-vs-resource-log rules.

### 0.3 Managed vs. forked parser — a real, measured gap

The deployed pack examined contains **zero** occurrences of `related.user`, `threat.technique_id`, `threat.tactic_id`, or `data_stream.*`. Those are precisely the fields `azure_eventhub` 0.7.1 says it added:

> *"A `related.user` field now rolls up every user identifier found on an event (name, email, ID, effective ID) for correlation."*
> *"Events involving Azure secret/credential access or RBAC role assignment changes are now tagged with the relevant MITRE ATT&CK technique."*

**Implication:** any tenant running a config-layer fork (`<vendorAccountId>.azure_eventhub.*`) or a version below 0.7.1 gets **no `related.user` join key and no MITRE tags**, no matter what the managed integration's changelog promises. Config-level parsers override the integration bundle. Before writing any rule in §2 that keys on `related.user` or `threat.technique_id`, diff `GET /v3/configurations/:id/parsers` against the managed bundle for that tenant.


## 1. What log categories matter (value per GB)

### 1.1 Eligibility first, volume second — the finding that reorders everything

The usual framing ("rank Azure logs by value per GB") produces the wrong answer, because **the biggest-volume Azure log source cannot reach an Event Hub at all.**

**NSG flow logs and VNet flow logs are storage-account-only. There is no Event Hub destination.** This is structural, not a documentation gap: both are the same ARM resource type, `Microsoft.Network/networkWatchers/flowLogs`, and its complete property set (`CommonFlowLogPropertiesFormat`, api-version 2025-07-01) is `enabled`, `enabledFilteringCriteria`, `flowAnalyticsConfiguration`, `format`, `recordTypes`, `retentionPolicy`, `storageId`, `targetResourceId`. `storageId` is **required**. There is **no** `eventHubAuthorizationRuleId`, no `eventHubName`, no workspace destination. ([ARM template reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.network/networkwatchers/flowlogs))

> *"Flow data is sent to Azure Storage from where you can access it and export it to any visualization tool, security information and event management (SIEM) solution, or intrusion detection system (IDS) of your choice."* — [NSG flow logs overview](https://learn.microsoft.com/en-us/azure/network-watcher/nsg-flow-logs-overview)
> *"Flow data from virtual network flow logs is sent to Azure Storage."* — [VNet flow logs overview](https://learn.microsoft.com/en-us/azure/network-watcher/vnet-flow-logs-overview)

**Do not confuse this with NSG *diagnostic* logs.** An NSG does have diagnostic-setting resource logs that stream to Event Hub — categories `NetworkSecurityGroupEvent` and `NetworkSecurityGroupRuleCounter` — but they are not flow logs and, decisively:

> *"**The source IP address for the communication isn't logged.**"* — [Manage NSG logs](https://learn.microsoft.com/en-us/azure/virtual-network/virtual-network-nsg-manage-log)

An NSG rule-counter log tells you a rule was hit. It does not tell you by whom. `NetworkSecurityGroupFlowEvent` is a **blob-container label inside flow-log JSON**, not a selectable diagnostic-setting category — anyone who says they will select it in a diagnostic setting and point it at Event Hub is describing something that does not exist.

**Consequence:** getting flow data into an Event Hub pipeline requires custom glue — storage account → Event Grid/blob trigger → Function or Logic App → Event Hub. Microsoft ships no first-party path. Price that as an engineering project, not a checkbox, or scope flow logs out and cover the same ground with Defender XDR network events (§5.2).

**Retirement:** *"Network security group (NSG) flow logs **retire on September 30, 2027**. Because the feature is retiring, it no longer supports new NSG flow logs creation. Migrate to virtual network flow logs… After the retirement date, Azure no longer supports traffic analytics enabled for NSG flow logs, and deletes existing NSG flow log resources in your subscriptions."* Do not build new collection on NSG flow logs. *(The widely repeated "June 30, 2025 no-new-creation" date could **not** be confirmed from Microsoft primary source — cite only 2027-09-30.)*

### 1.2 The volume monster — the answer is two answers

| Question | Answer |
|---|---|
| Highest-volume Azure security log source **overall** | **NSG / VNet flow logs** — per-flow records at 1-minute intervals, every allow *and* every deny |
| Highest-volume source **among Event-Hub-eligible sources** | **AKS `kube-audit`** (where AKS is in scope), with **Entra `NonInteractiveUserSignInLogs`** and **Storage `StorageRead`** close behind |

**Microsoft carries an explicit cost warning on `kube-audit`** and names the cheaper alternative in the same breath:

> **Warning.** *"You can incur substantial cost when you collect resource logs for AKS, particularly for `kube-audit` logs. Consider the following recommendations to reduce the amount of data collected: Disable `kube-audit` logging when not required. **Enable collection from `kube-audit-admin`, which excludes the `get` and `list` audit events.**"* — [Monitor AKS](https://learn.microsoft.com/en-us/azure/aks/monitor-aks)

The reference page states the split precisely: `kube-audit` *"Contains all Kubernetes API Server audit logs **including** events with the get and list verbs"*; `kube-audit-admin` *"Contains Kubernetes API Server audit logs **excluding** events with the get and list verbs. These events are useful for monitoring resource modification requests made to the Kubernetes API."* ([AKS monitoring data reference](https://learn.microsoft.com/en-us/azure/aks/monitor-aks-reference)) — i.e. `kube-audit-admin` keeps exactly the mutating operations a SOC cares about and discards the read chatter that drives the bill.

Because flow logs cannot reach Event Hub, **they will never appear on your Event Hub bill** — and a cost model that assumes they are the driver will be wrong in both directions. The three sources that will actually dominate an Event Hub feed are the three above.

**Microsoft's own quantification of the non-interactive gap** — the single most useful sizing sentence available:

> *"Some sign-in categories contain large amounts of log data, depending on your tenant’s configuration. In general, the non-interactive user sign-ins and service principal sign-ins can be **5 to 10 times larger** than the interactive user sign-ins."* — [Stream Microsoft Entra logs to an event hub](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-stream-logs-to-event-hub)

That is the number to size throughput units against. Enabling `NonInteractiveUserSignInLogs` on a tenant already streaming `SignInLogs` does not add a bit — it multiplies the identity feed by roughly 6–11×.

**Activity Log is, by Microsoft's own framing, cheap:** *"The activity log **doesn't typically capture read operations**"* and *"Azure retains activity log events for 90 days… You aren't charged for entries during this time, regardless of volume."* This is why it wins on value per GB — it is a pure control-plane, write-only-ish stream.

**Storage diagnostics carry a self-inflicted amplification trap:** *"When you view a storage account in the Azure portal, the operations called by the portal are also logged. For this reason, you may see operations logged in a storage account even though you haven't written any data to the account."* Storage Analytics docs go further, noting that logging every invalid/unauthenticated request enables a **cost-amplification abuse scenario** — an external party can inflate your log bill by generating garbage requests. `StorageRead` is the single most dangerous category to enable without thought.

### 1.3 The ranking — value per GB, Event-Hub-eligible sources

| # | Source | EH-eligible? | Volume shape | Security value | Verdict |
|---|---|---|---|---|---|
| 1 | **Activity Log — `Administrative`** | ✅ subscription diag setting | **Low** | **Highest.** Every ARM create/update/delete/action, including all RBAC changes. This is the entire Azure control plane and the substrate for §2 and §3. | **Collect always. Non-negotiable. Cheapest security value in Azure.** |
| 2 | **Entra `AuditLogs`** (Graph or EH) | ✅ tenant diag setting | **Low** | **Highest.** Directory changes: role grants, consent grants, CA policy edits, credential additions, guest invites. | **Collect always.** |
| 3 | **Entra `SignInLogs`** (interactive) | ✅ tenant diag setting | **Medium** | **Very high.** The authentication surface — impossible travel, spray, legacy auth, MFA state. | **Collect always.** Mind the Graph-API-needs-P1 constraint (§4.1). |
| 4 | **Activity Log — `Security`** | ✅ | **Very low** | **High.** *"Contains the record of any alerts generated by Microsoft Defender for Cloud."* Parsed to `event.category:"threat"`, `type:"alert"` (§0.2). | **Collect always.** Effectively free. |
| 5 | **Key Vault `AuditEvent`** | ✅ **per-vault** diag setting | **Low–medium** (spiky; high on `KeySign`/`SecretGet`-heavy apps) | **Very high.** The only place secret *reads* are visible — `SecretGet`, `SecretListVersions`. The management-plane Activity Log does **not** contain them (§4.5). | **Collect on vaults holding production secrets.** Skip dev vaults if volume bites. |
| 6 | **Defender for Cloud alerts** | ✅ **continuous export**, not a diagnostic setting | **Smallest by orders of magnitude** | **Very high** per byte — curated, already-triaged detections. | **Collect always.** Note the mechanism differs: subscription-level continuous export, or Azure Policy at the root management group for tenant-wide. |
| 7 | **Entra `ServicePrincipalSignInLogs`** | ✅ | **Medium–high** (part of the 5–10× multiple) | **High.** Machine identity abuse — the §5.3 chain. Parsing added in `azure_eventhub` 0.4.1. | **Collect.** The best available detection surface for compromised app credentials. |
| 8 | **Activity Log — `Policy`** | ✅ | **Low** | **Medium.** Policy assignment/exemption changes — a governance-bypass signal, and an under-used one. | **Collect** — it is nearly free. |
| 9 | **Entra `ProvisioningLogs`** | ✅ (**P1/P2 required** — Free = No) | **Low** | **Medium.** SCIM/HR-driven account lifecycle; catches provisioning-connector abuse. | **Collect if licensed.** |
| 10 | **Entra `RiskyUsers` / `UserRiskEvents`** | ✅ (**P2 for real detail**) | **Low** | **High if P2, near-worthless below.** At P1 the Graph risk fields return the literal string `hidden` (§4.1). | **Collect only at P2.** At P1 it is volume without signal. |
| 11 | **Entra `ManagedIdentitySignInLogs`** | ✅ | **Medium** | **Medium** for detection, **very high as a heartbeat.** Flat, machine-driven, no diurnal cycle — the most reliable dead-man canary in the estate (§6.2). Parsing added in 0.4.1. | **Collect** — justify it on monitoring value, not detection value. |
| 12 | **AKS `kube-audit-admin`** | ✅ | **Medium** | **High** *if* you run AKS. Microsoft: *"excluding events with the get and list verbs… useful for monitoring resource modification requests"* — it keeps the mutating operations, which are the ones that matter. | **Collect this instead of `kube-audit`.** |
| 13 | **Activity Log — `Alert`** | ✅ | **Very low** | **Medium.** Azure Monitor alert-rule fires. Mostly ops, occasionally the only trace of a suppressed control. | **Collect** — free. |
| 14 | **Activity Log — `ServiceHealth`** / **`ResourceHealth`** | ✅ | **Low** | **Low security value, real triage value.** Distinguishes "we are under attack" from "Azure is having a bad day" — the correct first question during an §6 absence alert. | **Collect** — cheap, and it prevents wasted incident hours. |
| 15 | **Entra `NonInteractiveUserSignInLogs`** | ✅ | **Very high — 5–10× interactive** | **Medium.** Token refreshes. Genuinely catches token replay and stale-session abuse, but the signal-to-volume ratio is poor. | **Defer.** Enable deliberately, after sizing, with a specific detection in mind. This is the #1 unplanned cost blowout on Azure identity feeds. |
| 16 | **Storage `StorageRead`** | ✅ **per sub-resource** (blob/file/queue/table) | **Very high** | **Low–medium.** Data-plane exfil visibility, but drowned in portal noise and vulnerable to cost-amplification abuse. | **Do not collect broadly.** Enable per-account only on genuinely sensitive storage, with a specific exfil detection. |
| 17 | **AKS `kube-audit`** | ✅ | **Very high — the EH-eligible monster.** Microsoft: *"You can incur substantial cost… particularly for `kube-audit` logs"* | **Medium.** Includes every `get`/`list`; `kube-audit-admin` gives you the mutating subset for a fraction of the bytes. | **Do not collect.** Microsoft's own guidance: *"Disable `kube-audit` logging when not required."* Use `kube-audit-admin`. |
| 18 | **Storage `Transaction` metric** (`AllMetrics`) | ✅ **but degraded** | **Tiny** | **Low.** *"Metrics with dimensions are exported as flattened single-dimensional metrics and aggregated across dimension values"* — you lose `ApiName`, `ResponseType`, `Authentication`, i.e. everything that made it useful for security. | **Skip.** |
| 19 | **Activity Log — `Autoscale`** | ✅ | **Low** | **Very low.** Pure ops. | **Skip** unless correlating a resource-exhaustion incident. |
| 20 | **Activity Log — `Recommendation`** | ✅ | **Low** | **Very low.** Advisor output — posture advice, not events. | **Skip.** |
| — | **NSG flow logs** | ❌ **storage only** | Very high | High (would be) | **Cannot get here from there.** Custom glue or skip. **Retiring 2027-09-30 — do not build new.** |
| — | **VNet flow logs** | ❌ **storage only** | **Higher than NSG** — *"can lead to a higher volume of log data"* because it captures gateway/platform traffic too | High (would be) | **Cannot get here from there.** Custom glue only. |

### 1.4 The one-line answer

**Turn on the entire Activity Log and Entra `AuditLogs` + `SignInLogs` on day one — they are low-volume, high-value, and everything in §2 and §3 depends on them.** Add Key Vault `AuditEvent` on production vaults and Defender for Cloud continuous export. Then stop, measure for two weeks, and only afterwards decide on `NonInteractiveUserSignInLogs`, `StorageRead`, and AKS — the three that will otherwise quietly become 80% of the bill for a minority of the signal.

**Two architectural constraints to design around before any of this:**
- *"For regional resources, the destination must be in the same region as the monitored resource."* A multi-region tenant needs **one Event Hub namespace per region**, not one central hub.
- *"Each resource can have up to five diagnostic settings."* Storage needs **four separate diagnostic settings per account** (blob/file/queue/table are distinct sub-resources) — that budget goes fast in an estate that already streams to Sentinel.


## 2. Detections unlocked

### 2.0 How to read this table

- **Feed** — which integration must be onboarded. `EH-Activity` = `azure_eventhub` Activity Log; `EH-Resource` = `azure_eventhub` resource/diagnostic logs; `Graph` = `microsoft_graph_api` (poll, not Event Hub); `XDR` = `microsoft_defender_xdr_eventhub`.
- **ACS fields** are from the verified roster (`GET /v1/acs/field-selection`). Azure `operationName` lands in flat **`action`** — verified against a deployed parser (§0.2), *not* `event.action` (no such ACS field) and *not* `event.code`.
- **⚠ verify landing** marks a row where the Azure source field is real but which ACS field it lands in is **not** confirmed for that category. Confirm on a live tenant before deploying; do not guess.
- Match `action` **case-insensitively** — live Activity Log casing varies (§3.1).
- Count with `count_distinct` on `event.id`, never raw `count()` — delivery is at-least-once and duplicates are expected (§4.7).
- **Seven of these eighteen rows key on `related.user`**, which §0.3 confirmed **absent** from a forked customer config. Diff `GET /v3/configurations/:id/parsers` against the managed bundle for the target tenant before deploying any of them; where it is missing, fall back to `user.email` (§5.1). The same applies to `threat.technique_id` in row #7.

### 2.1 The detections

| # | Detection | Feed | Required category | Fields / condition | MITRE |
|---|---|---|---|---|---|
| 1 | **Impossible travel** | Graph *(EH fallback if Entra Free — **unverified**, see §0.1)* | `SignInLogs` | Same `related.user`, two `event.outcome:"success"` sign-ins where `source.geo.country_iso_code` differs and implied velocity > 900 km/h; window 24 h. Suppress when `source.as_org` matches a known VPN/proxy egress. | T1078.004 |
| 2 | **Password spray** | Graph *(EH fallback if Entra Free — **unverified**, see §0.1)* | `SignInLogs` | `count_distinct(related.user) >= 15` sharing one `source_ipv4` with `event.outcome:"failure"` in 30 min, **and** `count_distinct(error.code) <= 2` (a spray hits one error code — usually invalid-password — while a scanner produces many). Escalate hard if any one success follows from the same `source_ipv4` within 60 min. | T1110.003 |
| 3 | **Legacy-auth sign-in** | Graph *(EH fallback if Entra Free — **unverified**, see §0.1)* | `SignInLogs` | Sign-in where the client app is a legacy protocol (POP/IMAP/SMTP/MAPI/ActiveSync/"Other clients"). **⚠ verify landing** — clientAppUsed has no obvious ACS home; expect `ext.*` or `service.name`. Any `event.outcome:"success"` on legacy auth is high severity: legacy protocols cannot enforce MFA. | T1078.004, T1550 |
| 4 | **MFA fatigue / push bombing** | Graph | `SignInLogs` | `>= 5` sign-in attempts for one `related.user` with `event.outcome:"failure"` and an MFA-denied/timeout `error.code` in 10 min, **followed by** one `event.outcome:"success"` with `user.mfa:true` from the same `source_ipv4`. The trailing success is what makes this an incident rather than noise. | T1621 |
| 5 | **Risky OAuth consent grant** | Graph | `AuditLogs` (`directory_audits`) | `action` matches `Consent to application` or `Add delegated permission grant`, and the granted scopes include high-risk permissions (`Mail.Read*`, `Files.Read.All`, `Directory.ReadWrite.All`, `offline_access`). Alert **always** on tenant-wide admin consent to a first-seen `service.origin_id`. | T1528, T1550.001 |
| 6 | **Service principal credential added** | Graph | `AuditLogs` | `action` matches `Add service principal credential` / `Update application – Certificates and secrets management`. Cross-reference `user.target.name` (the app) against `service.origin_id` values already seen signing in. **A credential added to an app that has never authenticated is a backdoor, not an operation.** | T1098.001 |
| 7 | **Owner / Global Admin role assignment** | **EH-Activity** + Graph | Activity Log `Administrative`; Entra `AuditLogs` | Azure RBAC: `action` =~ `Microsoft.Authorization/roleAssignments/write` with the role definition resolving to Owner or User Access Administrator. Entra: `action` =~ `Add member to role` where `user.target.roles` includes Global Administrator / Privileged Role Administrator. 0.7.1 already MITRE-tags RBAC changes → check `threat.technique_id`. | T1098.003 |
| 8 | **Conditional Access policy modified or disabled** | Graph | `AuditLogs` | `action` matches `Update conditional access policy` or `Delete conditional access policy`. **Treat *modify* as equal severity to *delete*** — adding one excluded user is the real-world attack; deleting the policy is the amateur version. Requires diffing the policy body, which lands in `message` / `ext.*` — **⚠ verify landing**. | T1556.009, T1562 |
| 9 | **🔴 Diagnostic setting deleted** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.Insights/DiagnosticSettings/Delete`, `event.outcome:"success"`. Aggregate on `event.id` (the Azure `correlationId`) to collapse the start/success pair into one alert; **suppress** when a successful `*/DELETE` on the **parent** `resource.id` appears in the same **time** window — that is a parent-resource teardown, not tampering. (The parent deletion is a separate ARM operation with its own `correlationId`, so the suppression must join on time + parent resource, never on a shared `event.id`.) See §3 — and note this detection **cannot** cover the Entra tenant-scoped case. | **T1562.008** |
| 10 | **Diagnostic setting modified (the quiet version)** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.Insights/DiagnosticSettings/Write` on a resource that **already had** a setting. Categories removed or destination repointed is functionally a deletion and is invisible to #9. | T1562.008 |
| 11 | **Event Hub / collector key regenerated** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.EventHub/namespaces/authorizationRules/regenerateKeys/action` (also the `.../eventhubs/authorizationRules/...` form). Stops ingestion with no diagnostic-setting change at all. **Do not include `listkeys/action`** — it is read-equivalent and fires on every legitimate config read. | T1562.008 |
| 12 | **Key Vault bulk secret read** | **EH-Resource** | Key Vault `AuditEvent` (**per-vault** diag setting) | `count_distinct(resource.name) >= 10` for one `related.user` **or** one `service.origin_id`, where `action` matches `SecretGet` / `SecretListVersions`, `event.outcome:"success"`, in 10 min. Baseline per vault first — CI/CD service principals legitimately read many secrets on deploy; humans do not. **Requires `azure_eventhub` ≥ 0.7.1 or identity is null (§4.6).** | T1552.001, T1555 |
| 13 | **NSG opened to 0.0.0.0/0** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.Network/networkSecurityGroups/securityRules/write`, `event.outcome:"success"`, where the rule body has `access=Allow`, `direction=Inbound`, `sourceAddressPrefix` in (`*`, `0.0.0.0/0`, `Internet`). Rule body lands in `message` / `ext.*` — **⚠ verify landing**. Severity by destination port: 3389/22/1433/3306/5432 = critical. | T1562.007, T1021 |
| 14 | **Mass resource deletion** | **EH-Activity** | Activity Log `Administrative` | `count_distinct(resource.id) >= 20` for one `related.user` where `action` ends in `/delete` and `event.outcome:"success"`, in 15 min. Baseline against your IaC pipelines — a Terraform destroy looks identical, so exclude by `service.origin_id` of known automation, never by user name. | T1485, T1531 |
| 15 | **Guest user invited** | Graph | `AuditLogs` | `action` matches `Invite external user` / `Add user` where the user type is Guest. Low severity alone; **high** when the same `related.user` is added to a privileged group or role within 24 h — that pair is the real detection. | T1136.003 |
| 16 | **PIM elevation outside window** | Graph | `AuditLogs` | `action` matches `Add member to role completed (PIM activation)`; alert when the activation falls outside business hours, or has no linked ticket reference in `message`, or activates a role the user has never previously activated. **First-ever activation of a role by a user is the highest-value variant.** | T1078.004, T1098.003 |
| 17 | **Defender for Cloud plan downgraded** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.Security/pricings/write`. ⚠ **Fires identically on enable and disable** — whether the target tier is recoverable from the record body is unverified. Route to triage, not to a pager. | T1562.001 |
| 18 | **Storage account public access enabled** | **EH-Activity** | Activity Log `Administrative` | `action` =~ `Microsoft.Storage/storageAccounts/write` where the body sets `allowBlobPublicAccess=true` or disables the network ACL default-deny. **⚠ verify landing** of the property body. Pair with #14 — mass-read-then-expose is an exfil pattern. | T1530, T1567 |

### 2.2 Three notes that decide whether these actually work

**Sequencing beats singletons.** Rows 5+6, 15+7, and 13+14 are each far stronger as a pair than alone. A consent grant is noise; a consent grant followed by a first-ever service-principal sign-in and a Key Vault read (#5 → #7 of §5.3) is an incident. Build the singletons first for coverage, then invest the tuning budget in the sequences — that is where the false-positive rate collapses.

**Every row marked ⚠ has the same root cause.** Azure puts the interesting detail — the rule body, the CA policy diff, the granted scopes, the storage ACL — inside `properties`, a free-form object whose shape varies per resource provider. Abstract's parser lifts named fields to ACS and the rest to `ext` (100-field cap) or `labels`. **Before writing any ⚠ row, pull a real sample of that operation from the tenant and look at where the property actually landed.** Guessing here produces a rule that validates cleanly, deploys cleanly, and never fires — the worst failure mode in detection engineering, because it looks like coverage.

**Rows 1–6, 8, 15, 16 need the Graph feed, not Event Hub.** Nine of eighteen detections here depend on interactive Entra identity data, which per §0.1 is parsed on the Graph API integration. **An Azure Event Hub onboarding alone delivers roughly half this table.** That is the single most important expectation to set before a customer signs off on scope — and the Graph path needs Entra P1 (§4.1).


## 3. The blinding attack

Deleting a diagnostic setting is the cheapest, quietest way to blind a SOC in Azure. It is not an exploit, it needs no malware, it produces no failure, and to a monitoring dashboard it looks exactly like a quiet Sunday. It is ATT&CK **T1562.008 — Impair Defenses: Disable or Modify Cloud Logs**.

### 3.1 The operation and where it is recorded

**Category: `Administrative`.** Azure's own schema doc is unambiguous:

> *"Administrative | Contains the record of all create, update, delete, and action operations performed through Resource Manager… If the operation type is Write, Delete, or Action, the records of both the start and success or fail of that operation are recorded in the Administrative category. Administrative events also include any changes to Azure role-based access control in a subscription."*
> — [activity-log-schema](https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/activity-log-schema)

**Exact operation names:**

| Scope | Operation string |
|---|---|
| **Azure resource** diagnostic setting deleted | `Microsoft.Insights/DiagnosticSettings/Delete` |
| Azure resource diagnostic setting created/modified | `Microsoft.Insights/DiagnosticSettings/Write` |
| (variant) | `Microsoft.Insights/ExtendedDiagnosticSettings/Delete` / `/Write` |
| **Entra tenant** diagnostic setting deleted | `microsoft.aadiam/diagnosticsettings/delete` — note the tenant provider and the all-lowercase `diagnosticsettings` |

> ⚠️ **Match case-insensitively, never with `==`.** Live Activity Log `operationName` casing varies. Microsoft's own Sentinel rule uses `=~` and Sigma normalises to uppercase. In ACS terms the value lands in flat **`action`** (§0.2), so the predicate is a case-insensitive comparison on `action`, not an exact-term match.

### 3.2 The self-referential trap — and why it is really *two* traps

This is the part that gets stated too simply. There are two tiers, and only one of them is genuinely self-referential.

**Tier 1 — Azure resource diagnostic settings: NOT self-referential, and this is good news.**
When an attacker deletes the diagnostic setting on a Key Vault, a storage account, or an NSG, that deletion is recorded in the **Azure Activity Log** — a *different* stream, produced by Resource Manager, exported by a *different* diagnostic setting (the subscription-level Activity Log export). The Key Vault goes dark; the record of it going dark still reaches you. The stream survives.

The trap here is only that it is **one deletion away from becoming Tier 2**. An attacker who first deletes the *subscription's Activity Log* diagnostic setting has cut the branch they are standing on — the deletion of the Activity Log export is itself an Administrative Activity Log event, which is routed by the export being deleted. Whether that final record escapes is a race, not a guarantee. Practically: you may get the event, you may not, and you cannot design a control that assumes you will.

**Tier 2 — Entra tenant diagnostic settings: genuinely self-referential and genuinely blind.**
This is the real problem, and it is worse than the Azure-resource case in three compounding ways:

1. **It is not in the Azure Activity Log.** Entra diagnostic settings are **tenant-scoped**. They have no subscription-scoped `resourceId`, and the Activity Log stream you export from a subscription is subscription-scoped. A tenant-scoped deletion has nowhere to land in it. *(Reasoning from the scoping model, not a quoted Microsoft sentence — verify against a live tenant before relying on the negative.)*
2. **It is not in the Entra audit-activity reference either.** A search of Microsoft's `entra-docs` repository for "diagnostic" in `identity/monitoring-health/reference-audit-activities.md` returns **zero hits**. Microsoft does not document this deletion as a catalogued Entra audit activity.
3. **Even if it is written to Entra `AuditLogs`, that record travels through the pipeline that was just deleted.** This is the pure self-referential case: the only stream that would carry the evidence is the stream being switched off. A detection that consumes Entra AuditLogs over that diagnostic setting cannot, even in principle, reliably observe its own termination.

> **Do not expect Entra diagnostic-setting deletion to appear in your Event Hub Activity Log stream.** Any detection built on that assumption is a control that has never been tested and will fail silently on the day it matters. If your Entra logs also reach Abstract over the **Graph API** integration (§0.1), that is a genuinely independent path and is the closest thing to a real detective control for Tier 2 — the attacker would have to also revoke the app registration's permissions, which is itself a loud `directory_audits` event.

**The general principle:** *a detection whose evidence travels over the channel being attacked is not a detection, it is a coincidence.* Any control against telemetry tampering must either ride a different channel or be built on **absence**, which requires no cooperation from the attacker at all.

### 3.3 The positive detection (build it, but do not trust it alone)

Microsoft ships this as Sentinel rule `AzDiagSettingsDeleted.yaml` (id `6e95aef3-a1e0-4063-8e74-cd59aa59f245`, Medium, DefenseEvasion / T1562.008). Its core logic, and the reason it is worth copying rather than writing from scratch:

```kql
AzureActivity
| where OperationNameValue =~ "MICROSOFT.INSIGHTS/DIAGNOSTICSETTINGS/DELETE"
| summarize TimeGenerated = arg_max(TimeGenerated, Properties),
    ActivityStatusValue = make_set(ActivityStatusValue, 5),
    take_any(Caller, CallerIpAddress, OperationName, ResourceGroup, Resource)
    by CorrelationId, _ResourceId, OperationNameValue
| extend ResourceHierarchy = split(_ResourceId, "/")
| extend MonitoredResourcePath = strcat_array(array_slice(ResourceHierarchy, 0, array_length(ResourceHierarchy)-5), "/")
| join kind=leftanti (
    AzureActivity
    | where OperationNameValue !~ "MICROSOFT.INSIGHTS/DIAGNOSTICSETTINGS/DELETE"
        and OperationNameValue endswith "/DELETE"
        and ActivityStatusValue has_any ("Success", "Succeeded")
    | project _ResourceId
) on $left.MonitoredResourcePath == $right._ResourceId
```

**The `leftanti` join is the entire value of this rule.** It suppresses the case where the diagnostic setting vanished because its *parent resource* was deleted — decommissioning a VM deletes its diagnostic settings as a side effect, and without this join the rule fires on every legitimate teardown and gets muted within a month. Port that suppression into any ACS translation: aggregate on `event.id` (the Azure `correlationId`, §0.2) and exclude cases where another successful `*/DELETE` on the parent `resource.id` shares the window.

**Also detect the quieter variants** — deletion is the loud version; these are the ones that get used by anyone competent:
- `Microsoft.Insights/DiagnosticSettings/Write` that *removes* categories or repoints the destination — a modification, not a deletion, and invisible to any rule that only watches `/Delete`.
- `Microsoft.EventHub/namespaces/authorizationRules/regenerateKeys/action` — rotates the key the collector authenticates with, so ingestion stops with no diagnostic-setting change at all. *(Note: `listkeys/action` is read-equivalent and fires on every legitimate configuration read — do not lump it in with `regenerateKeys`.)*
- `Microsoft.EventHub/namespaces/Delete` / `.../eventhubs/Delete`, `Microsoft.OperationalInsights/workspaces/delete`.
- `Microsoft.Insights/ActivityLogAlerts/Delete`, `Microsoft.Insights/ScheduledQueryRules/Delete` — killing the alert instead of the log.
- `Microsoft.Security/pricings/write` — downgrading a Defender plan. ⚠️ **Fires identically on enable and disable**; whether the target tier is recoverable from the record's `properties` is unverified. Treat as a triage lead, not an alert.

### 3.4 The compensating control — absence of data

Positive detection of the deletion is best-effort. **Absence-of-data alerting is the control that actually holds**, because it requires nothing from the attacker: the attacker's own success is the signal.

**Exact alert condition:**

```
FOR EACH (data_stream.dataset, cloud.project_id)  observed in the last 7 days
WHEN     count(events where ingested_time within the last <W>) == 0
AND      count(events in the same window 7 days ago) > 0
THEN     fire, severity HIGH
```

with `<W>` per source from §6.2 — 30 minutes for machine-driven streams (`ManagedIdentitySignInLogs`, Defender XDR endpoint), 6 hours for Activity Log `Administrative`, 60 minutes against a same-hour-last-week baseline for `SignInLogs`.

Three non-negotiables, each of which has bitten this exact pattern before:

1. **Key on `ingested_time`, not `@timestamp`.** `@timestamp` is Azure's event clock and moves with upstream lag; a 124-minute Azure lag has previously been misread as a total outage on precisely this mistake. `ingested_time` is when *we* received it, which is the only thing an absence alert is actually asking about.
2. **The 7-day-ago arm is mandatory, not a refinement.** Without it, the rule pages for every source that was legitimately decommissioned, and it cannot distinguish "no data" from "my query is silently returning zero" — `_exists_`, bare `*` and `term`/`match` on dynamic text fields all return 0 **without erroring** on this platform. The 7-day arm is the built-in positive control: a syntax problem zeroes both arms and the rule stays quiet instead of paging falsely.
3. **Add the subscription-coverage alert (§6.3 Alert C).** Per-dataset absence still misses the highest-value case: one subscription out of forty going dark while tenant-wide volume barely moves. `distinct_count(cloud.project_id)` over 24 h falling below the trailing 7-day distinct count is the only alert that catches a single-subscription blinding, and it is the direct compensating control for Tier 1 above.


## 4. What arrives broken or missing

This is the section that decides whether the onboarding is judged a success in week two. Every item below is something a SOC discovers *after* go-live unless it is checked before.

### 4.1 Entra sign-in log licensing — the answer is not the one most people give

The commonly repeated claim is "sign-in logs need P1." That is **wrong as stated, and right in a way that matters more.**

Microsoft's licensing table ([licensing](https://learn.microsoft.com/en-us/entra/fundamentals/licensing), [howto-access-activity-logs](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-access-activity-logs)):

| Capability | Entra ID Free | P1 / P2 |
|---|---|---|
| Audit logs | Yes | Yes |
| **Sign-in logs** | **Yes** | Yes |
| **Provisioning logs** | **No** | **Yes** |
| Health | No | Yes |
| Microsoft Graph activity logs | No | Yes |
| Usage and insights | No | Yes |

**The split that actually bites: portal = Free, Graph API = P1.**

> *"You must have a Microsoft Entra ID P1 or P2 license to download sign-in logs by using the Microsoft Graph API."* — [Graph signIn resource](https://learn.microsoft.com/en-us/graph/api/resources/signin)

Unlicensed tenants get `Authentication_RequestFromNonPremiumTenantOrB2CTenant`. **This is a direct constraint on Abstract's architecture:** §0.1 concluded that Entra depth lives on the Graph API integration — and that integration cannot pull sign-ins at all in a Free tenant. In an Entra Free tenant, the Event Hub diagnostic-setting path is the *only* route to sign-in data, and it is the path with the shallower parser. Establish the customer's SKU in scoping, not in troubleshooting.

**Risk data is P2, and P1 is a trap.** From the [signIn resource](https://learn.microsoft.com/en-us/graph/api/resources/signin) on `riskDetail`, `riskLevelAggregated`, `riskLevelDuringSignIn`:

> *"Details for this property are only available for Microsoft Entra ID P2 customers. All other customers are returned `hidden`."*

So a P1 tenant's risk fields arrive **populated with the literal string `hidden`** — not null, not absent. A detection thresholding on risk level will match `hidden` as a value and behave unpredictably. [ID Protection](https://learn.microsoft.com/en-us/entra/id-protection/overview-identity-protection) confirms Risky users at Free/P1 is *"Limited Information… No details drawer or risk history"* and risk reports over Graph are **P2-only**. `RiskyServicePrincipals` / `ServicePrincipalRiskEvents` need **Workload Identities Premium** — a separate SKU again.

**⚠️ Not documented, do not assert:** Microsoft publishes **no per-category licence statement** for `NonInteractiveUserSignInLogs`, `ServicePrincipalSignInLogs`, or `ManagedIdentitySignInLogs`. Treat as undocumented rather than free. `ADFSSignInLogs` licensing is inferable via the Usage-and-insights row but never stated in one sentence.

### 4.2 Propagation delay — plan for days, not minutes

**Azure resources: 90 minutes, not the 15 everyone quotes.**

> *"After you create a diagnostic setting, data should start flowing to your selected destinations within 90 minutes."* — [Diagnostic settings in Azure Monitor](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings)

**Entra: Microsoft's own docs give three different numbers, all currently published.**

| Page | Stated delay |
|---|---|
| [howto-configure-diagnostic-settings](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-configure-diagnostic-settings) | *"It might take up to **three days** for the logs to start appearing in the destination."* |
| [howto-export-risk-data](https://learn.microsoft.com/en-us/entra/id-protection/howto-export-risk-data) | *"You might need to wait around **15 minutes** for the data to start appearing…"* |
| [reference-log-latency](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/reference-log-latency) | *"…expect a delay of **24 hours** before reporting data appears in those tools"* and *"a delay of **up to three days**"* |

**Commit to 24 hours–3 days for a new Entra destination.** The 15-minute figure appears on one page and is contradicted by two. Promising 15 minutes in a kickoff creates a false "the integration is broken" escalation on day one. Also: *"When you upgrade from a free version of Microsoft Entra Premium P1 or P2, you should expect a delay of roughly 24 hours…"*

Steady-state, once flowing, Activity Log is fast: *"Activity log entries are usually available for analysis and alerting within **3 to 20 minutes** of the event occurring"*; resource logs *"usually available within 3 to 10 minutes end-to-end."* **⚠️ Steady-state Entra sign-in/audit latency is not currently documented** — the old percentile table has been removed. Do not quote a number.

### 4.3 History limits — the feed is forward-only

- **Azure Activity Log retains 90 days, then deletes.** *"Azure retains activity log events for 90 days and then deletes them."*
- **Creating a diagnostic setting does not backfill.** Explicitly for Entra: *"Log Analytics only has visibility into data as it is streamed. Events prior to enabling the sending of events from Microsoft Entra ID don't appear."* ⚠️ For Azure Activity Log this is strongly implied but never stated in one sentence — treat as implied.
- **Entra native retention:** Audit and Sign-ins — **7 days Free / 30 days P1 / 30 days P2**. Risky sign-ins 7 / 30 / 90 *(⚠️ contradicted as 7/30/30 on the risk-export page — a live Microsoft doc inconsistency; do not quote a single number to a customer)*.
- **Retroactive access does not exist:** *"Can I see last month's data after getting a premium license? **No**, you can't."* And *"Log retention changes aren't retroactive."*

**Operational consequence:** on day one of an incident, your Azure history is exactly as deep as the feed is old. If the feed was enabled three weeks ago, the 90-day Activity Log window is irrelevant — you have three weeks. Say this out loud during onboarding.

- **Diagnostic settings per resource: 5.** *"Each resource can have up to five diagnostic settings."* ⚠️ That is the **Azure resource** limit; the Entra tenant surface publishes **no number**. Do not assume 5 there.

### 4.4 The Event Hub envelope gotcha that breaks Activity Log parsing

**The `category` field in the Event Hub `records[]` envelope is NOT the Activity Log category.** Over Event Hub, Activity Log uses the *resource log* schema, and Microsoft's mapping table is explicit:

| Resource log property (what Event Hub delivers) | Activity Log REST property | Note |
|---|---|---|
| `operationName` | `operationName.value` | |
| **`category`** | **part of the operation name** | **Always "Administrative"** |
| **`properties.eventCategory`** | **`category`** | *"If `properties.eventCategory` isn't present, category is 'Administrative'"* |
| `resultType` / `resultSignature` | `status.value` / `substatus.value` | |
| `callerIpAddress` | `httpRequest.clientIpAddress` | |
| `identity` | claims + authorization | |

Microsoft's own sample record shows `"category": "Write"` — derived from the operation-name suffix — and contains **no** `properties.eventCategory` at all, so the doc does not demonstrate the fallback it describes.

**This is exactly the discriminator a parser has to get right, and Abstract's does:** the deployed pack examined in §0.2 runs *two* category scripts, one on `azure.logs.category` and one on `azure.logs.eventCategory`, covering both shapes. That is the correct design — but it means **`event.category` on your Event Hub feed can legitimately contain `"Write"` on some events and `"Administrative"` on others**, depending on whether the producing resource emitted `properties.eventCategory`. Spot-check the distribution of `event.category` values on a live tenant before writing any rule that pins it (§2 flags every affected row).

### 4.5 Categories that do not arrive over Event Hub

*(See §1 for the full eligibility table.)* The recurring surprises:
- **Entra tenant-scoped diagnostic-setting deletion** — §3.2 Tier 2. Not in the subscription Activity Log, not in Entra's audit-activity reference.
- **Key Vault secret reads are data-plane, not Activity Log.** `SecretGet` lives in the vault's **`AuditEvent`** resource-log category and requires a diagnostic setting **on the vault itself**. *"All secret operations have the `Secret<action>` format, such as `SecretGet` and `SecretListVersions`."* The subscription Activity Log carries only the management-plane `MICROSOFT.KEYVAULT/VAULTS/SECRETS/*` operations. **A team that enables only the subscription Activity Log gets zero visibility into secret reads and usually does not know it.**

### 4.6 Documented parser defects — the spot-check list

`azure_eventhub` 0.7.1's changelog is the highest-value QA checklist available, because each entry is a defect that shipped. Verify each on a live tenant after onboarding:

| 0.7.1 fix (verbatim) | What to check |
|---|---|
| *"The subscription ID could be silently overwritten by the Azure AD tenant ID in `cloud.project_id`… The tenant ID now maps to `cloud.origin.account_id`"* | `cloud.project_id` must hold a **subscription** GUID; `cloud.origin.account_id` the **tenant** GUID. If they are equal, you are pre-0.7.1 — and every per-subscription rule and the §6.3 coverage alert are silently wrong. |
| *"Fixed User identity (name, ID, email, MFA status, tenant) from being dropped entirely for Key Vault audit events, and for many Activity Log events"* | `user_name` / `user.email` / `user.mfa` non-null on Key Vault `AuditEvent`. Null here breaks §5.3 outright. |
| *"Added the missing mapping and a dedicated pipeline for VPN events, so they're now parsed instead of falling through unrecognized"* | VPN / P2S events parsed rather than raw. |
| *"`location_s` … was mapped to `destination.geo.location`, a coordinate field; it now maps to `cloud.region`"* | `cloud.region` = `centralus`-style string; `destination.geo.location` must **not** contain a region name. |
| *"A `related.user` field now rolls up every user identifier…"* | `related.user` present. **Confirmed absent in the forked pack examined (§0.3).** |
| *"Events involving Azure secret/credential access or RBAC role assignment changes are now tagged with the relevant MITRE ATT&CK technique"* | `threat.technique_id` populated on those events. **Also confirmed absent in the fork.** |
| *"Added mappings for client user agent, trusted service name, and TLS version, which were previously discarded"* | `user_agent` populated. |

Also from 0.4.4: *"Events without a top-level `records` key (e.g. Microsoft Defender for Cloud assessment events) were serialized with `str()` into Python dict repr, which the parser could not unmarshal."* If Defender for Cloud assessments are in scope, confirm ≥ 0.4.4.

**Fields that commonly arrive null on this feed regardless of version:** `user_name` on system/managed-identity operations (there is no human); `source_address` on operations initiated by Azure services rather than a client; `user.mfa` outside sign-in categories; `host_name` on control-plane events (Activity Log describes ARM resources, not hosts). **Do not treat these as parser defects** — they are structurally absent, and a rule requiring them will just never fire.

### 4.7 Transport-layer failure modes worth pre-empting

- **Basic tier retains events for 1 day.** Standard 7 days, Premium/Dedicated 90. **A weekend outage on a Basic namespace is unrecoverable data loss.** Standard is the floor for a security feed.
- **Compacted event hubs are unsupported:** *"You can't use a compacted event hub because it requires the message to have a partition key, which Azure Monitor doesn't include."*
- **Region affinity:** *"Event hubs must be in the same region as the resource that you're monitoring if the resource is regional."*
- **Firewall:** *"You must enable Allow trusted Microsoft services to bypass this firewall setting."* — a very common silent-zero cause.
- **Throttling:** exceeding purchased throughput units throttles ingress with `EventHubsException` / `ServiceBusy`. Auto-inflate is **Standard-tier only** and *"doesn't automatically scale down"*.
- **Sizing anchor (Microsoft's own, from the [Entra→Event Hub streaming doc](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-stream-logs-to-event-hub)):** *"the non-interactive user sign-ins and service principal sign-ins can be **5 to 10 times larger** than the interactive user sign-ins."*
- **Delivery is at-least-once, by design.** `azure_eventhub` 0.7.0: *"Duplicates remain possible on crash-before-commit or rebalance; eliminate them with downstream dedup on partition + offset/sequence-number."* Any counting or threshold detection (§2 password spray, mass deletion) must tolerate duplicates — use `count_distinct` on a stable identifier such as `event.id` (the Azure `correlationId`), not raw `count()`.


## 5. Correlation value

Event Hub on its own is a control-plane feed. Its value multiplies only when an Azure action can be tied to the identity that took it, the endpoint that identity was sitting at, and the app that carried the token. Three scenarios that actually close, with the join key stated explicitly.

### 5.1 Compromised identity → cloud control-plane abuse (identity + endpoint + cloud)

**Chain:** Entra risky/impossible-travel sign-in (Graph API `signins` / `risk_detections`) → Defender XDR device alert or suspicious process on that user's endpoint (`microsoft_defender_xdr_eventhub`) → privileged Azure action minutes later (`azure_eventhub`, `product:"Azure Activity Logs"`, e.g. `action` = `Microsoft.Authorization/roleAssignments/write`).

**JOIN KEY: `related.user`.** This is the only field that works across all three, and it is exactly what 0.7.1 was built for — *"rolls up every user identifier found on an event (name, email, ID, effective ID)."* The three sources disagree on which identifier they carry natively: Event Hub Activity Log gives you `identity.claims` (UPN + email + objectId), Graph gives you UPN, Defender XDR gives you the account name/SID from the device. Joining on flat `user_name` alone will silently miss the Activity Log side, because Azure claims frequently carry the **objectId UUID** rather than the UPN for service-assisted and non-interactive operations.

**Fallback key when `related.user` is absent** (forked parser, pre-0.7.1 — see §0.3): `user.email`. It is populated on both the Event Hub side (from the `emailaddress` claim) and the Graph side.

**Enrichment lever:** the Graph API integration can populate the built-in Abstract Identity Model (`__abstract_identity__`) with directory roles, app-role assignments, group memberships and OAuth2 grants. Built-in-model lookups are the enrichment path that has been observed to actually resolve at runtime. But note the model's `User_Name` key holds the **Entra objectId UUID**, not the UPN (changed deliberately in Graph 1.3.0 *"so records correlate with the `principalId`/`userId` UUIDs in role assignments and sign-in logs"*). So the enrichment join is objectId → identity record, and your rule must supply the objectId, not the UPN.

### 5.2 Network exposure → actual exploitation (cloud + network + endpoint)

**Chain:** NSG security rule written to allow `*`/`0.0.0.0/0` inbound (`azure_eventhub`, Activity Log Administrative, `action` = `Microsoft.Network/networkSecurityGroups/securityRules/write`) → inbound connection from an external address to a VM behind that NSG → Defender for Endpoint network event / firewall block on that host.

**JOIN KEY: `resource.id` → `host_name`, cross-checked on `related.hosts`.** The Activity Log side identifies the target only as an ARM resource ID (`/subscriptions/…/networkSecurityGroups/<nsg>`); the endpoint side identifies it as a device FQDN. You need one asset lookup in between — either a populated Asset Model, or a `resource.id`-to-hostname mapping maintained as a model.

This chain is only worth building if the Defender XDR side is present, because **NSG flow logs themselves are the missing link and are not simply available over Event Hub** (see §1/§4). Defender XDR 1.0.1 makes this viable where it previously was not: *"Corrected source/destination and connection direction for Defender for Endpoint network events, including inbound connections, firewall blocks, and internet scans."* Before 1.0.1 the direction was wrong, so any inbound-connection correlation written against an older version was inverted.

**Secondary key:** `source_ipv4` / `related.ipv4` — join the external attacker IP seen in the Defender network event against `source_address` on the Activity Log record that opened the rule, to catch the case where the same actor both opened the hole and walked through it.

### 5.3 Illicit consent grant → service principal → secret theft (identity + SaaS + cloud)

**Chain:** user consents to a malicious OAuth app, or an admin grants tenant-wide consent (Graph API `directory_audits`, `Consent to application` / `Add app role assignment grant to user`) → that application authenticates as a service principal (`azure_eventhub` `ServicePrincipalSignInLogs`, parsing added in 0.4.1) → the service principal reads secrets from Key Vault (`azure_eventhub`, Key Vault `AuditEvent` resource log).

**JOIN KEY: `service.origin_id`.** This is the Azure AD **application ID (appid)**, lifted from `identity.claims.appid` by the parser. It is the single strongest cross-source key in the whole Azure estate, because unlike a username it is stable, it is present on machine-to-machine calls where no human identity exists, and it appears identically in the consent-grant audit record, the SP sign-in, and the Key Vault data-plane audit event.

**This chain is the one that most directly justifies the Event Hub feed.** Graph API alone gives you the consent grant. Only the Event Hub resource-log stream gives you what the app then *did* to Key Vault — and 0.7.1 specifically fixed the identity attribution on that leg: *"Fixed User identity (name, ID, email, MFA status, tenant) from being dropped entirely for Key Vault audit events."* On any version below 0.7.1 this correlation is broken by construction, because the Key Vault leg carries no identity at all.

**Supporting keys:** `event.id` (Azure `correlationId`) ties together the multiple Activity Log records emitted by a single ARM operation — use it to collapse a `Start`/`Accept`/`Success` triplet into one logical action rather than alerting three times.


## 6. Absence-of-data monitoring

"The pipeline is up" is not a security control. An Event Hub feed can be perfectly healthy at the transport layer while one Azure subscription, one Entra log category, or one Key Vault has gone dark — because a diagnostic setting was deleted, a subscription was moved, a licence lapsed, or a consumer group stalled on one partition. **Absence-of-data alerting must be per source, and "source" means per `data_stream.dataset` per subscription, not per integration.**

### 6.1 Clock discipline — the rule that makes this work at all

**Key on `ingested_time`, never `@timestamp`.** `@timestamp` is the vendor's event time; it moves when Azure lags, when a forwarder replays, or when a parser mis-parses a timezone. A staleness alert built on `@timestamp` reports an outage whenever Azure is merely slow — a 124-minute upstream lag has previously been read as a total outage on exactly this mistake. `ingested_time` is the platform's own receipt clock and is the only honest answer to "when did we last actually receive anything from this source."

Corollary: an ingest-health query must also avoid the silent-zero traps. `_exists_`, bare `*`, and `term`/`match` clauses on dynamic text fields return **0 without erroring**, which is indistinguishable from a real outage. Every absence rule needs a **positive control** — a companion query proving the same predicate returns non-zero on a known-good window — before it is allowed to page anyone.

### 6.2 What healthy looks like, per source

Baseline each stream over 14 days and record the floor, not the average. Azure feeds are strongly diurnal and weekly; a single global threshold will either page every Sunday or never fire.

| Source (`data_stream.dataset` / `product` + `event.category`) | Healthy shape | Sensible dead-man window |
|---|---|---|
| Activity Log — `Administrative` | Bursty, business-hours-weighted, near-zero at night; **never zero across a full weekday** | **6 h** with zero events |
| Activity Log — `Security` / `Alert` (`event.category:"threat"`, `type:"alert"`) | Sparse and irregular by nature | Do **not** dead-man this; alert on the *carrier* (Administrative) instead |
| Activity Log — `Policy` | Steady low rate tied to deployment cadence | 24 h |
| Entra `SignInLogs` (Graph) | Strong daily sine wave; floor is well above zero even at 03:00 in any org with global staff or scheduled jobs | **60 min** below 20% of the same-hour-last-week baseline |
| Entra `AuditLogs` (Graph) | Steady, business-hours-weighted | 4 h |
| Entra `ServicePrincipalSignInLogs` / `ManagedIdentitySignInLogs` (Event Hub) | **Flat and machine-driven — the most reliable heartbeat in the estate** | **30 min** with zero events |
| Key Vault `AuditEvent` | Flat if apps poll secrets; spiky if not | 2 h if flat-shaped, 24 h if spiky |
| Defender XDR (endpoint) | Near-constant, proportional to online device count | **30 min**; also alert on distinct-`host_name` count dropping >20% |
| Defender for Cloud alerts | Sparse | Do not dead-man; monitor the continuous-export config instead |

**Machine-driven streams are your canary.** `ManagedIdentitySignInLogs` and Defender XDR endpoint telemetry have no diurnal cycle and no human dependency, so a 30-minute zero on either is a real signal with almost no false-positive cost. Human-driven streams need same-hour-last-week comparison, not an absolute floor.

### 6.3 The exact alerts to build

**Alert A — per-dataset dead-man (the primary control).**

```
GROUP BY   data_stream.dataset, cloud.project_id
WINDOW     sliding, length = <dead-man window from 6.2>
CONDITION  count() == 0
   AND     the same (dataset, subscription) pair produced count() > 0
           in the equivalent window 7 days ago
SEVERITY   high
```

The seven-day self-reference is what stops this firing on sources that were intentionally decommissioned or never existed. It is also the check that survives the silent-zero trap: if the query language is returning 0 for a syntax reason, the 7-day-ago arm returns 0 too and the rule stays quiet rather than paging falsely.

**Alert B — freshness / lag, separate from volume.**

```
CONDITION  now() - max(ingested_time) > 30 minutes
GROUP BY   data_stream.dataset, cloud.project_id
SEVERITY   medium
```

Runs alongside A, not instead of it. A catches "nothing is arriving"; B catches "things are arriving but they are three hours old" — the Event Hub consumer-lag / partition-stall failure mode, which A cannot see because the backlog eventually drains and the counts look fine in aggregate.

**Alert C — subscription coverage drift.**

```
CONDITION  distinct_count(cloud.project_id) over 24h
           < distinct_count(cloud.project_id) over the preceding 7d
SEVERITY   high
```

This is the one that catches a single subscription's diagnostic setting being deleted while the tenant-wide feed stays loud. Without it, one subscription going dark inside a 40-subscription estate is invisible — the aggregate volume barely moves. **This is the compensating control for §3 and the single most important alert in this section.**

**Alert D — parse-quality floor (broken, not absent).**

```
CONDITION  count(where action is null OR user_name is null AND related.user is null)
           / count(*)  over 1h  > <baselined ratio + 3 sigma>
GROUP BY   data_stream.dataset
SEVERITY   medium
```

Data arriving unparsed is an outage that every volume-based alert reports as healthy. Given the 0.7.1 defects in §4 — identity dropped on Key Vault events, VPN events falling through unrecognized — a null-rate monitor is not paranoia, it is the specific detector for the failure mode this integration has actually shipped.

### 6.4 Where these alerts live — a build, not a checkbox

`/v1/alerts` on the platform is Prometheus-style **pipeline-health** monitoring (forwarder offline, connector errors) with **email-only** delivery. It is the right place for "the Event Hub consumer is down." It is **not** where per-dataset absence alerting lives: Alerts A–D are aggregation rules in the detection engine, keyed on `data_stream.dataset`, and they have to be authored. Budget for that — teams routinely assume absence monitoring ships in the box and discover otherwise during their first silent outage.

Two platform facts that constrain the build:
- Per-source datasets are only reliably distinguishable where the parser sets them. Graph API 1.5.3 explicitly added *"a stable dataset name per Graph event type so detections can target a specific source"*; the Event Hub path's older/forked parsers may not set `data_stream.*` at all (confirmed absent in the deployed pack examined in §0.3). **If `data_stream.dataset` is empty on your Event Hub feed, group Alerts A–C on `product` + `event.category` + `cloud.project_id` instead** — coarser, but it works with what the parser actually emits.
- Routing an alert anywhere other than email requires an Action Integration (e.g. Teams/Slack); it is not a delivery-channel toggle.


## SOC_LENS

Highest security value per GB on an Azure Event Hub feed is the **Activity Log `Administrative` category** (every ARM create/update/delete and all RBAC change, and by Microsoft's own statement it *"doesn't typically capture read operations"*, so it stays small), followed by **Entra `AuditLogs`**, **Entra interactive `SignInLogs`**, **Activity Log `Security`** (Defender for Cloud alerts, effectively free), and **Key Vault `AuditEvent`** — the only place secret *reads* (`SecretGet`) are visible, since the subscription Activity Log carries management-plane vault operations only; defer `NonInteractiveUserSignInLogs` (Microsoft: non-interactive and service-principal sign-ins *"can be 5 to 10 times larger than the interactive user sign-ins"*), Storage `StorageRead`, and AKS `kube-audit` (use `kube-audit-admin`) until volume is measured. **NSG and VNet flow logs cannot reach an Event Hub at all** — the `Microsoft.Network/networkWatchers/flowLogs` resource has only a required `storageId` destination and no Event Hub property, so the overall volume monster is invisible to this pipeline and the Event-Hub-eligible monster is AKS `kube-audit` (Microsoft warns of *"substantial cost… particularly for `kube-audit` logs"* and directs you to `kube-audit-admin`, which *"excludes the `get` and `list` audit events"*); NSG flow logs also retire 2027-09-30. **The blinding attack is diagnostic-setting deletion (`Microsoft.Insights/DiagnosticSettings/Delete`, Activity Log `Administrative`, ATT&CK T1562.008 — match case-insensitively on ACS flat `action`, and suppress parent-resource teardown), with two tiers:** an Azure *resource* setting's deletion still lands in the separate Activity Log stream, but an **Entra tenant-scoped** setting (`microsoft.aadiam/diagnosticsettings/delete`) is tenant-scoped with no subscription `resourceId`, is absent from Entra's audit-activity reference, and any record of it would travel over the very stream being deleted — a detection cannot observe its own termination, so the only sound control is **absence-of-data alerting keyed on `ingested_time` (never `@timestamp`), grouped by `data_stream.dataset` + `cloud.project_id`, with a mandatory same-window-7-days-ago arm as its positive control**, plus a `distinct_count(cloud.project_id)` coverage alert that catches one subscription going dark inside a large estate. In Abstract specifically, `azure_eventhub` 0.7.1 maps Azure `operationName` → flat **`action`**, `callerIpAddress` → `source_address`, `resultType` → `event.outcome`, `correlationId` → `event.id`, and writes the raw Azure category into **`event.category`** (a dynamic text field where `term`/`match` silently return zero — use `query_string`); 0.7.1 also added the `related.user` roll-up and MITRE tagging on secret-access and RBAC events, both of which were **confirmed absent from a forked customer config**, so diff `GET /v3/configurations/:id/parsers` before writing any rule that depends on them. **Deepest Entra parsing lives on the `microsoft_graph_api` poll, not Event Hub** — roughly half the detection table needs it, and it requires Entra **P1** (portal sign-in logs are Free, but *"You must have a Microsoft Entra ID P1 or P2 license to download sign-in logs by using the Microsoft Graph API"*; P2 for risk detail, where P1 returns the literal string `hidden`) — and plan onboarding for a **24-hour-to-3-day** first-data delay (Microsoft's own docs give 15 min, 24 h and 3 days on three live pages; Azure resources are 90 minutes), with no backfill and a 90-day Activity Log ceiling.

