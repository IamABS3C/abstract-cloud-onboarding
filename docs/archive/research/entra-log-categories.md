# Entra ID diagnostic-setting log categories — verified reference

**Researched 2026-08-25.** Every claim below is quoted from Microsoft Learn, cross-checked
against the upstream markdown in `MicrosoftDocs/entra-docs` so the quotes are literal source
text rather than a paraphrase. Claims that could NOT be verified are marked as such and are
just as important as the ones that could — several of them are things people routinely assert.

---

## The categories

From [concept-diagnostic-settings-logs-options](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-diagnostic-settings-logs-options).
There is no single list on the page; each category is its own section.

| Category | What it carries |
|---|---|
| `AuditLogs` | Changes to applications, groups, users and licenses |
| `SignInLogs` | Interactive user sign-ins |
| `NonInteractiveUserSignInLogs` | Sign-ins on behalf of a user, e.g. by a client app |
| `ServicePrincipalSignInLogs` | App / service principal sign-ins |
| `ManagedIdentitySignInLogs` | Managed identity sign-ins |
| `ProvisioningLogs` | Provisioning from non-Microsoft apps (Workday, ServiceNow) |
| `ADFSSignInLogs` | AD FS application sign-in activity |
| `RiskyUsers` | Users at risk based on sign-in activity |
| `UserRiskEvents` | ID Protection risk detections |
| `RiskyServicePrincipals` | Service principals ID Protection flagged risky |
| `ServicePrincipalRiskEvents` | Risky sign-in events for service principals |
| `RiskyAgents` | Agents ID Protection flagged risky |
| `AgentRiskEvents` | Individual detections behind a risky agent |
| `NetworkAccessTrafficLogs` | Entra Internet Access / Private Access |
| `EnrichedOffice365AuditLogs` | Enriched logs for Entra Internet Access |
| `MicrosoftGraphActivityLogs` | Every HTTP request hitting the tenant through Graph |
| `RemoteNetworkHealthLogs` | Global Secure Access remote-network health |
| `MicrosoftServicePrincipalSignInLogs` | First-party Microsoft service-to-service auth. Opt-in, preview |
| `CustomSecurityAttributeAuditLogs` | Configured separately in the Custom security attributes section |
| `B2CRequestLogs` | Appears only in the ARM/Bicep sample, not in the Entra doc list |

**Doc typo worth knowing:** the Entra page literally spells it `NonInteractiveUserSIgnInLogs`
(capital "I" in "SIgn"). The [ARM/Bicep reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.aadiam/diagnosticsettings)
spells it `NonInteractiveUserSignInLogs`. One category, one typo — not two categories.

**A page that does not exist as commonly cited:** `azure-monitor/reference/supported-logs/microsoft-aadiam-tenants-logs`
returns HTTP 200 but its canonical link is the generic logs index, and the string "aadiam"
appears zero times in the served HTML. There is no per-category `microsoft.aadiam/tenants`
table to quote. Do not cite it.

---

## The volume question — Microsoft publishes the ratio

This is the citable number for "which category is the volume monster," from
[howto-stream-logs-to-event-hub](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-stream-logs-to-event-hub):

> "Some sign-in categories contain large amounts of log data, depending on your tenant's
> configuration. In general, the non-interactive user sign-ins and service principal sign-ins
> can be **5 to 10 times larger** than the interactive user sign-ins."

Sizing figures from [concept-log-monitoring-integration-options-considerations](https://learn.microsoft.com/en-us/entra/identity/monitoring-health/concept-log-monitoring-integration-options-considerations):

> - Audit log events use around **2 KB** of data storage
> - Sign-in log events use on average **11.5 KB** of data storage
> - A tenant of about **100,000 users could incur about 1.5 million events per day**
> - Events are batched into about 5-minute intervals and sent as a single message

Graph activity logs, per [the overview](https://learn.microsoft.com/en-us/graph/microsoft-graph-activity-logs-overview):
a 100,000-user tenant produces ~**1,000 GiB/month** to storage and ~**4.8 million Event Hubs
messages/month**. At 1,000 users it is 14 GiB and 62,000 messages. That is a steep curve and
it is a category people enable without checking.

**Non-interactive sign-ins are aggregated before export**, which softens the raw ratio.
Identical sign-ins differing only by timestamp collapse into one row with a count, keyed on
application + user + IP + status + resource ID. Worth knowing before sizing from event counts.

---

## Licensing — and the assumption that turns out to be wrong

From the [licensing include](https://learn.microsoft.com/en-us/entra/fundamentals/licensing#microsoft-entra-monitoring-and-health):

| Capability | Entra ID Free | P1 / P2 |
|---|---|---|
| Audit logs | Yes | Yes |
| Sign-in logs | Yes | Yes |
| Provisioning logs | **No** | Yes |
| Custom security attributes | Yes | Yes |
| Health | **No** | Yes |
| Microsoft Graph activity logs | **No** | Yes |
| Usage and insights | **No** | Yes |

ID Protection categories (`RiskyUsers`, `UserRiskEvents`, `RiskyServicePrincipals`,
`ServicePrincipalRiskEvents`, `RiskyAgents`, `AgentRiskEvents`) sit behind the **P2** banner.
Global Secure Access categories (`NetworkAccessTrafficLogs`, `EnrichedOffice365AuditLogs`,
`RemoteNetworkHealthLogs`) need P1/P2 plus the Global Secure Access product.

**NOT VERIFIED — and this matters.** There is no Microsoft statement that
`NonInteractiveUserSignInLogs`, `ServicePrincipalSignInLogs`, `ManagedIdentitySignInLogs` or
`ADFSSignInLogs` require P1/P2 *as diagnostic-setting categories*. All 80 files in
`docs/identity/monitoring-health/` were grepped for `P1`/`P2`/`premium license`; no such
statement exists. The nearby true statements are about API and *report* access, not the
export category:

> "**Error: Neither tenant is B2C or tenant doesn't have premium license**: Accessing sign-in
> reports requires a Microsoft Entra ID P1 or P2 license."

So "you need P1 for non-interactive sign-in logs" is a claim to avoid making. Retention also
differs by licence — audit and sign-ins are 7 days on Free vs 30 on P1/P2; risky sign-ins are
7 / 30 / 90.

---

## Scope: tenant, and it is not regional

The Entra diagnostic setting is **tenant-scoped**. Established by the
[ARM/Bicep/Terraform reference](https://learn.microsoft.com/en-us/azure/templates/microsoft.aadiam/diagnosticsettings)
rather than by prose — the Bicep sample declares `targetScope = 'tenant'` and the Terraform
sample declares `parent_id = "/"`.

Access needed: **Security Administrator** for general settings; **Attribute Log Administrator**
for custom security attribute logs. And:

> "The subscription and Event Hubs namespace must both be associated with the Microsoft Entra
> tenant from where you're streaming the logs."

**The region rule does not apply here.** Azure Monitor's constraint is conditional:

> "For regional resources, the destination must be in the same region as the monitored
> resource (applies to Storage accounts and Event Hubs)."

An Entra tenant is not a regional resource, so a single hub serves it regardless of region.
This is the same shape as the Activity Log being subscription-scope rather than regional, and
it is why only *resource* logs force one namespace per region.

---

## Corrections to what we had written

**Propagation is up to 90 minutes, not 15.** From
[diagnostic-settings](https://learn.microsoft.com/en-us/azure/azure-monitor/platform/diagnostic-settings):

> "After you create a diagnostic setting, data should start flowing to your selected
> destinations **within 90 minutes**."

I had written "allow up to ~15 minutes before concluding a new setting is broken" in the Event
Hub node. That is wrong and it is the expensive direction to be wrong in — it would have people
tearing down a working configuration during a customer call. Corrected.

**Graph activity logs can take up to 2 hours** in less common cases, per the Graph overview.

**Manage + Send + Listen is corroborated.** Independently confirms the security lens finding:

> "Streaming to event hubs requires `Manage`, `Send`, and `Listen` permissions. To update the
> diagnostic setting to include streaming, you must have the `ListKey` permission on that
> Event Hubs authorization rule."

Two independent sources now say a `Send`-only rule may not satisfy Azure Monitor. The Bicep
template creates `abstract-diagnostics-send` with `rights: ['Send']`. **Live-test this before
shipping** — if Send-only fails, the honest customer statement is "the diagnostics rule needs
Manage," not "here is a least-privilege producer key."

---

## Two new hard constraints

> "You can't use a **compacted event hub** because it requires the message to have a partition
> key, which Azure Monitor doesn't include."

> "Diagnostic settings can't access event hubs when **virtual networks are enabled**. You must
> enable **Allow trusted Microsoft services** to bypass this firewall setting."

The second corroborates the silent-failure entry already in the Event Hub node. The first is new
and would be a baffling failure to debug.

Also: a single diagnostic setting can define no more than one destination of each type, and each
resource can have **at most 5 diagnostic settings**. The destination need not be in the same
subscription, and Azure Lighthouse covers the cross-tenant case.

---

## Restrictions by tenant type and cloud

**Azure AD B2C** — only `AuditLogs` and `SignInLogs` are supported, and:

> "B2C-related audit events are currently not included."

A B2C tenant also cannot have a subscription associated with it, which is why B2C needs extra
setup steps that a normal Entra tenant does not.

**Global Secure Access categories are unavailable in government clouds:**

> "Global Secure Access is not available in the US Government community cloud High (GCC-H),
> Department of Defense cloud and other Govt/Sovereign cloud environments."

**Graph activity logs ARE available in all national clouds** — Global, US Gov L4, US Gov L5
(DOD), and China operated by 21Vianet.

**NOT VERIFIED:** no Entra category is documented as available to Log Analytics or Storage but
excluded from Event Hub. The destination-selection text is destination-agnostic. Also not
verified: any Azure Government or Azure China restriction on the Entra diagnostic setting
itself.

**A category can be selectable and still emit nothing.** `NetworkAccessTrafficLogs` is visible
in the portal but produces no data unless the organisation actually uses Entra Internet Access
or Private Access — a silent-failure shape worth remembering:

> "Even if you select a log category, you might not see any data until the feature is generally
> available."

---

## Throughput units — not specified

**NOT VERIFIED.** Neither the Entra Event Hub page nor the Azure Monitor diagnostic-settings
page states a throughput-unit requirement or minimum for Entra log streaming. The only
capacity value on any Learn page is illustrative, in the ARM sample: `sku: { capacity: 1, name:
'Basic' }` with `isAutoInflateEnabled: false`. Size from measured volume, not from a
documented minimum, because there is not one.

The event hub *name* is optional in the ARM resource — if omitted, the default event hub is
selected.
