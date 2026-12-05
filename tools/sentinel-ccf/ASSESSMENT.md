# Abstract CCF and threat intelligence for Microsoft Sentinel: assessment

Lab work: 2026-11-08 in a private lab subscription (evidence and lab helpers are on branch `sentinel-ccf`, folder `lab/`, and are not published). Nothing here touched `main.bicep`.

Labels: **measured** (run in the lab, evidence file in `lab/evidence/` or shot in `shots-src/ccf/`), **documented** (URL, retrieved 2026-11-08), **inferred**.

## Short answer

A CCF Push connector's Deploy button can create Abstract's whole lane model in one click. Measured: one Deploy created the Entra app, secret, DCE, a DCR with 12 dataflows (the Abstract `_CL` table, 8 ASim tables, an Auxiliary lake table, `OktaV2_CL`, `CommonSecurityLog`), the tables and the role. Test events sent with the credentials it created landed in every lane. A third-party connector published in Microsoft's Azure-Sentinel repository does the same click for 3 `_CL` tables of its own telemetry.

## Evidence by option

### 1. CCF Push: lane model behind the Deploy button

What Microsoft says:
- Documented, https://learn.microsoft.com/azure/sentinel/create-push-codeless-connector (ms.date 2026-01-28): `outputStream` "must match your table name with `Custom-` prefix and `_CL` suffix"; push is preview; deployment "requires the Microsoft Sentinel experience in the Azure portal" and "might fail" from Defender.
- Documented, the Azure portal Sentinel experience ends after 2027-03-31: https://learn.microsoft.com/azure/sentinel/connect-threat-intelligence-taxii and the Sentinel overview it links.

What Microsoft ships, against that text (repo files, Azure/Azure-Sentinel `master` @ c0c2dc26, 2026-11-07):
- Zscaler Internet Access 3.0.4: Push connector (`CloudNSSWebLogs_ccp`, checked in the package) whose DCR output is `Microsoft-CommonSecurityLog`, with no table in its template.
- SynqlyIntegrationConnector: one Push input stream `Custom-SynqlyASIM` fanned to 13 `Microsoft-ASim*` tables.

What was measured here (`lab/evidence/04-inventory-after-deploy.txt`, `08-verify-lanes.txt`, `10-verify-lanes-retry.txt`):

| Created by the one Deploy | Result |
|---|---|
| Entra app `Abstract Security Sentinel Push Connector` | created through Graph by the signed-in user |
| Client secret | shown once on the page, 40 chars, expires 2028-11-08 (2 years, set by the portal) |
| DCE | `ASI-<workspace customer id>`, created and named by the portal, not the name in the template |
| DCR | `Microsoft-Sentinel-Abstract-Push-DCR-<id prefix>`, 12 dataflows, our transforms kept |
| Tables | `AbstractEventLogs_CL`, `AbstractLake_CL` (Auxiliary), `OktaV2_CL`; ASim and CommonSecurityLog already exist |
| Role | Monitoring Metrics Publisher on the DCR for the new service principal |
| Connector record | `kind: Push`, holding app, stream, DCR and DCE values |

Non-`_CL` outputs were accepted: the DCR validator named only the lake table in its one rejection (below), and the live DCR carries all `Microsoft-ASim*` and `Microsoft-CommonSecurityLog` flows.

Test events, sent with the Deploy-created app (`05-send-push-test.txt`, HTTP 204 on the first attempt), run `ccfpush103639`:

| Lane | Result |
|---|---|
| `AbstractEventLogs_CL` | 5 rows (auth, netsession, okta, cef, nolane); the lake event correctly absent |
| `ASimAuthenticationEventLogs`, `ASimNetworkSessionLogs`, `ASimAuditEventLogs` | 1 row each |
| `_Im_NetworkSession` (Microsoft's parser) | returns the row |
| `CommonSecurityLog` | 1 row, CEF header in `DeviceVendor`/`DeviceProduct`/`Activity`/`LogSeverity`, `SourceIP`/`DestinationIP` from ACS |
| `OktaV2_CL` | 1 row from Microsoft's own transform over `event.original` |
| `AbstractLake_CL` (Auxiliary, via /search) | 1 row, the lake event only |

The first query returned 0 for the Abstract table five minutes after sending; the retry at 12 minutes returned 5. New-table latency, not a loss. The other 5 lanes were not exercised (dns, file, process, registry, websession): the DCR accepted them, no event was sent.

Limits found, and how they were handled:
- **Auxiliary table on first Deploy** (measured, `05-deploy-failed-notification.png`): the portal PUTs tables and submits the DCR immediately; the Auxiliary PUT returns 202, so the first click failed `InvalidOutputTable` on the lake flow. Fix in `build.py`: the Auxiliary table is created when the solution is installed. Proven on a clean workspace: one Deploy click, no error, 12 dataflows, 8 seconds of portal work (`14-fresh-workspace-first-click.txt`, `08-fresh-workspace-first-click.png`). That second workspace and its app were deleted afterwards.
- A notification pane left open over the page stops the Deploy click from raising its confirmation dialog (measured twice during capture). It is a capture artefact, but tell anyone scripting this.
- CEF lane routes only when `event.original` starts exactly with `CEF:`. Syslog-prefixed CEF (`<134>... CEF:0|...`) falls through to the Abstract table and is not in the CSL lane. Its header-to-column mapping is inferred from the CEF spec and is not proven against any vendor's content.
- Portal-only step: preview, Azure portal only per Microsoft, and that experience retires 2027-03-31. Not tested from the Defender portal.
- Secret lifecycle: one secret, two years, no rotation in the connector. Rotation must happen in Entra and be re-entered in Abstract.
- No DCR error logging: the portal creates the DCR without the diagnostic setting that `enableDcrErrorLogs` adds in the template path, so rejected or malformed events go nowhere you can read. The `DCRLogErrors` check here is empty for that reason, and it does not show there were no errors (measured: `az monitor diagnostic-settings list` on the DCR returns none).
- Deploy takes no parameters (measured: the confirmation is OK or Cancel). Lane choices are frozen at package build: which ASIM schemas, which lake categories, and whether routed events also stay in the Abstract table. As built they do, so every ASim, Okta and CEF event is stored twice (measured: auth, netsession, okta and cef all also appear in `AbstractEventLogs_CL`). `main.bicep` has a switch for each of these.
- Whether Abstract's real destination works against this DCR is **unproven**. The sender mirrors the payload shape of `azure-sentinel-solution/lab/send_test_events.py`, it is not the destination.

### 2. CCF Pull (RestApiPoller): Abstract insights

Target decision: both `AbstractInsights_CL` (column names kept for the shipped workbook, which reads `InsightId_s`/`Severity_s` etc.) and `ASimAlertEventLogs`. `SecurityAlert` is not writable: it is not Ingestion API supported on https://learn.microsoft.com/azure/azure-monitor/reference/tables-features (ms.date 2026-10-16), while `ASimAlertEventLogs` is.

API facts (`Abstracts APIPhany/openapi/openapi.complete.json`, pull of 2026-11-07, `x-abstract-source: live+documented`, verified `openapi`): `GET /v1/insights/`, Bearer auth, required header `x-as-vendor-account-id`, paging by `page_number`/`page_size`, and **no timestamp filter: only day-granular `created_date`**.

Measured against a lab-owned Azure Function serving the two complete records from the spec's QA1 capture, because QA1 is Tailscale-only and production is off-limits (`12-pull-poll-evidence.txt`, `13-pull-rows-sample.txt`, `13-pull-after-connect.png`):
- Connect from the portal created the DCR and table and reported "Deployment Succeeded".
- The poller sent `Authorization: Bearer <key>` and `X-AS-Vendor-Account-ID`; the mock returned 401 without them and 200 with them (both are logged). `created_date` was sent as `2026-11-08`.
- Rows landed in both `AbstractInsights_CL` and `ASimAlertEventLogs`, with status, severity and id mapped.

Limits:
- **Status changes do not sync.** `created_date` selects "only insights created on any of these days" (spec). An insight closed, re-scored or given a verdict on a later day is never fetched again, so Sentinel keeps its first-day state. This is the most important limit of the pull path.
- **Duplicates by design.** With only a day filter, every poll re-pulls that day's insights. Read with `summarize arg_max(TimeGenerated, *) by InsightId_s`. A timestamp filter (`updated_after`) on the Abstract API would remove this; that is an API gap, not a CCF limit.
- CountBasedPaging requests no page, then page 1, then page 2, and `/v1/insights/` treats no page as page 1, so a poll stored each record twice (measured: 2 records, 4 rows). The shipped template has paging off, one call with `page_size=500`, newest first: a poller created that way stored 2 rows per table from 1 request within a minute (`lab/evidence/15-pull-no-paging-poll.txt`). Days above 500 new insights lose the overflow.
- Updating an existing connector sent one request and stored nothing (measured twice, 10:59Z and 11:11Z; no rows after 11 minutes). Creating one sends a request whose rows land. Recurring polls after the first are unproven: the lab connector was only observed for its first poll. The final no-paging connector was created by `az rest` PUT, not through the portal's Connect.
- This has not run against a real Abstract tenant. `/v1/insights/` responses in production could differ from the 2 captured records.
- Fixed in build: `title` and `id` must be bracketed (`['title']`, `['id']`) in the transform, otherwise the DCR fails to compile.

### 3. Threat intelligence

Two write paths tested on `abstract-ti-lab-a.example` and `-b.example` (reserved names, nothing real uploaded):

| Check | A: STIX upload API | B: Logs Ingestion to `Microsoft-ThreatIntelIndicators` |
|---|---|---|
| Write | HTTP 200, empty body | HTTP 204 (DCR `Abstract-TI-Direct-DCR`) |
| `ThreatIntelIndicators` table | row present | row present |
| `threatIntelligence/main/queryIndicators` | present, 23 minutes on | **absent**, 23 minutes on |
| Defender portal Intel management | present (`Indicators (1)`) | **absent** |

Measured (`06`, `07`, `11-ti-management-view.txt`, `15-defender-intel-management-indicator-a.png`, `14-ti-blade-moved-to-defender.png`). In this workspace the Azure-portal blade redirects to Defender.

Meaning:
- The table is writable (documented on tables-features, measured). A row written that way is a log row, not an indicator: it never reaches the TI management view, so no expiry, revoke or dedup lifecycle. Whether `TI map` rules that read the table would match it is inferred, not proven. Do not recommend it.
- The upload API is the path. Documented, https://learn.microsoft.com/azure/sentinel/stix-objects-api: preview, ARM-audience token, Microsoft Sentinel Contributor on the workspace, 100 objects per call, about 10,000 per minute. QA1's Intel Gallery reports `totalRecords` 80,000 (a round total, possibly a cap); that many would take about 8 minutes at that rate (arithmetic, not measured).
- A TAXII feed is not available: Sentinel's TAXII connector is a client, documented at https://learn.microsoft.com/azure/sentinel/connect-threat-intelligence-taxii, and the Abstract spec has 0 `taxii` paths (Abstract is a TAXII client only, per the integration catalog in memory).

`ti/abstract_ti_to_sentinel.py` reads Intel Gallery records. The mapping is measured against QA1 `threat__intel__model_` (`Type` is `Domain`/`url`/`sha256_hash`; `N/A` means empty; `Labels` comes in four shapes). IP aliases are inferred, because no IP record was sampled. Model field names differ per tenant, so check `GET /v1/models/{id}` before pointing this at one.

Not built: the scheduler. Options are a Logic App with the Sentinel "Upload STIX Objects (Preview)" action (documented), or an Abstract-side export. Reading the Gallery requires an Abstract API key held in the job.

## Round 5 (2026-12-05): the Abstract API connector replaces the insights poller

`pull/` is now the **Abstract API connector**: four RestApiPoller connections on one connector page and one DCR
(`api_connector.py`). Proven against ACME (vendor account k5ZkaL1zrx) in scratch workspace `abs-r5-ccf-1205-ws`
(evidence 350 to 355 in `tools/sentinel-solution/lab/evidence/`):

| Poller | Endpoint | Table | Measured per poll (three or more polls each) |
|---|---|---|---|
| insights | `GET /v1/insights/?sort=-updated_at&page_size=200` | `AbstractInsights_CL`, `ASimAlertEventLogs` | 200 rows = the page; distinct ids 200 |
| rules | `GET /v3/rules/?page_size=1000&page_number=1` | `AbstractRules_CL` | 1000 rows, 1000 distinct = the API's `total_count` 1000 |
| volume | `GET /v1/dashboard/metrics?timeframe=1D` | `AbstractVolume_CL` | 72 rows = 3 series x 24 hours |
| mttx | `GET /v1/insights/dashboard/mttx?timeframe=30d` | `AbstractMttx_CL` | 1 row |

- CCF sent `Authorization: Bearer <key>` and `X-AS-Vendor-Account-ID` and ACME answered 200 (rows landed; a 401 stores nothing).
- No paging: every poll is one call, so no page is fetched twice. A day with more than 1000 rules, or a poll interval with more
  than 200 insight updates, loses the overflow (rules: ACME has exactly 1000; page 2 returned 0).
- `sort=-updated_at` works (descending, checked against ascending), so a status change made on a later day is picked up,
  which the old `created_date` window never did.
- The ASIM alert flow keeps insights updated in the last 20 minutes. No ACME insight was updated during the polls, so it
  wrote 0 rows from polling; a captured insight re-timed and posted to the stream landed once (evidence 355).
- Not available from the API by one call: hit counts per rule (`/v3/rules/` returns none; `sort_by=finding_count` is
  accepted, no count field comes back) and per-pipeline in/out (`/v3/pipelines/metrics/` needs pipeline ids). Hits per
  rule are counted in Sentinel from insights whose `CreatedByEntityType_s` is `rule`.
- The two volume series `Data Volume` and `Data Reduction` are stored as Abstract returns them; on ACME the reduction total
  was larger than the volume total, so what each series measures is not proven and no rate is computed from them.
- Lab ran a 5-minute window; the shipped windows are 15 minutes (insights) and 60 (the rest).
- The connector bills its own rows. As shipped, the rules poller writes the whole list every 60 minutes (1000 rows an hour on
  ACME, 24,000 a day), insights 200 rows every 15 minutes (19,200 a day), volume 72 an hour, mean times 1 an hour. Size the
  `_BilledSize` of these tables in the Cost & Value workbook before leaving the rules window at 60 minutes.
- Paging, measured against ACME (evidence 363): CountBasedPaging with `totalResultsJsonPath` is refused at create
  ("Missing PageCountPath", the API has no page count). Without it, pages of 500 stored 1500 rows for 1000 rules on every
  poll: the first page twice. So the pollers ship without paging; evidence 354 proves the single call returns every rule once.

## Options side by side

| Option | Automates | Limits | Published third-party example | Abstract's edge |
|---|---|---|---|---|
| CCF Push package (this) | App, secret, DCE, DCR with every lane, tables, role | Preview, Azure-portal step retiring 2027-03-31, 2-year secret, no DCR error logging, no parameters at Deploy so lane choices are fixed at build, every routed event stored twice, 12/20 dataflows used | Same button, 3 `_CL` tables, own telemetry only (repo 6acbb1dc) | Same click, 12 lanes: ASim + CSL + vendor native + lake |
| One-deploy solution (existing, main.bicep) | Data plane plus content, no portal step, no portal timer | Customer creates the app or uses the Graph template | No public equivalent | Keep for anyone not on Azure-portal Sentinel |
| RestApiPoller insights | Microsoft hosts the poller; 2 tables | Later status changes never arrive; re-pulls the day; 500 per poll | No public equivalent found | Replaces the Logic App on the Data Collector API, whose support ended 2026-09-14 (https://learn.microsoft.com/azure/azure-monitor/logs/custom-logs-migrate) |
| STIX upload | Indicators in table and management view, deterministic ids, TLP, labels | Preview; needs a scheduler and a Sentinel Contributor identity | Unsourced | Abstract's Intel Gallery of many feeds, sent as one curated source |
| TI via Logs Ingestion | Table rows only | Not in management view | n/a | Do not ship |
| TAXII server | Pull by Sentinel | Abstract has no server | n/a | Roadmap item only |

## Recommendation

1. Ship the Push package as the Content hub connector. It matches the published third-party connector's click and does more. Before publishing, prove it against the real Abstract destination in QA1 and resolve the two portal-experience risks (test from Defender; decide what happens after 2027-03-31).
2. Keep the one-deploy solution as the default for automation. Offer the connector as the portal path.
3. Treat the RestApiPoller as interim, blocked on an `updated_after` filter on `/v1/insights/`. Without it Sentinel never sees status changes made on a later day, and the poller re-pulls each day.
4. Deliver TI through the STIX upload API with `ti/abstract_ti_to_sentinel.py` behind a Logic App or an Abstract export. Drop the Logs Ingestion route.

## Files and how to deploy them

Run `python3 build.py` to regenerate `push/` and `pull/` from the repo's schema, ASIM routes and Okta lane. All files live in this folder.

Push, from the Azure portal: search **Deploy a custom template** > **Build your own template in the editor** > **Load file** > `push/mainTemplate.json` > **Save**. Pick the workspace's resource group, set `Workspace` and `Workspace-location` to the workspace, **Review + create**. Then Microsoft Sentinel in the Azure portal > **Data connectors** > **Abstract Security (Push, one-click lanes)** > **Open connector page** > **Deploy Abstract Security push connector resources** > **OK**. Copy the values into the Abstract Azure Sentinel destination; the stream is `Custom-AbstractEventLogs_CL`. Measured with `az deployment group create` for the install and the portal for Deploy; the custom-template screens themselves were not clicked.

Pull: same template steps with `pull/mainTemplate.json`. Then **Abstract Security Insights (API poller)** > **Add Abstract account**, enter the base URL, vendor account id and API key, **Connect**.

TI: `ti/abstract_ti_to_sentinel.py --workspace-id <id> --records <file>` with `AZ_TENANT_ID`, `AZ_CLIENT_ID`, `AZ_CLIENT_SECRET`; the app needs Microsoft Sentinel Contributor on the workspace. `ti/logs-ingestion-ti-dcr.json` is the lab probe, kept only as evidence.

Lab helpers: `lab/send_push_test.py`, `lab/mock-abstract-api/`, `lab/fixtures/`, `lab/evidence/`.

## Lab left running

`abstract-sentinel-ccf-lab` still holds the workspace, the push and insights DCRs, the DCE, the TI probe DCR, and the mock Function (storage, plan, App Insights). The Entra app `5910dd79-fd92-4b4d-91c3-0d3158351917` and its secret still exist; the only copy of the secret was deleted from the scratch folder. To tear down: delete the resource group and `az ad app delete --id 5910dd79-fd92-4b4d-91c3-0d3158351917`.
