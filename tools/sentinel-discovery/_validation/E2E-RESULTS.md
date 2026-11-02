# Abstract to Microsoft Sentinel: end-to-end results (QA1 lab)

Running log, newest last. Lab only: QA1 tenant IXu3wzoGTW and Abstract's own Azure subscription. Each line says what was
measured and how. Teardown ids: `live-run-v1.1/e2e-v2/qa1-e2e-v2-manifest.json` (QA1) and `live-run-v1.1/e2e-v2-ids.txt` (Azure).

## 2026-11-02

- **Template 1 (released main) with enableAsim=true on a new workspace: first deploy FAILED.** Every ASIM dataflow returned
  `InvalidOutputTable` because Sentinel had not yet provisioned the ASim tables; they appeared about 2 minutes later and the
  identical second deploy succeeded (catch-all + 8 ASIM dataflows). Fix needed in the template or the guide.
- App identity by `scripts/new-app-registration.sh --keyvault`: secret only in Key Vault; app holds Monitoring Metrics
  Publisher on the DCR only.
- QA1: new HTTP collector (copy of the API_AUTOMATION ACS parser), new Sentinel destination on the v2 DCR, routes from the
  collector, Abstract OKTA and API_AUTOMATION. The collector accepts a JSON array on `/v2/logs` only (`/v1/logs` 400/415).
- **Phase 11 through Abstract: PASSED.** 90 events (10 per ASIM schema + 10 catch-all only) sent to the collector: 90/90
  in AbstractEventLogs_CL; 10/10 in each of the 8 ASim tables; Microsoft's built-in `_Im_<Schema>` parser returned 10/10
  for each with no workspace parser installed; DCRLogErrors 0. First ASim rows appeared 10-15 minutes after the DCR was
  created (the catch-all had them within 5). Duplicate storage measured: 80 of 90 events are in both the catch-all and an
  ASim table (Phase 14 removes this).
- **Content Hub install of Microsoft solutions: PASSED.** Network Session Essentials 3.0.13 and Amazon Web Services 3.2.2
  installed into the v2 workspace from the Content Hub catalog package (`contentProductPackages/{id}` packagedContent,
  deployed as an ARM deployment, the same template the portal's Install runs).
- Abstract content pack 3.6.0 deployed by template into the same workspace after granting Microsoft Sentinel
  Automation Contributor to Azure Security Insights on the resource group (role granted 10:40, deploy 10:58 UTC):
  Succeeded. Installed solutions read back: Abstract Security 3.6.0, Amazon Web Services 3.2.2, Network Session
  Essentials 3.0.13.
- UEBA and entity analytics (Azure AD provider) switched on in the v2 lab workspace; the kit reads the UEBA data sources
  (AuditLogs, AzureActivity, SecurityEvent, SigninLogs) live. Kit run on the v2 workspace: 36/36 areas, 0 read errors.
- **Catch-all exclusion (new parameter excludeAsimFromAbstractTable):** the generated 10,877-character catch-all
  transformation was accepted by Azure (DCR deploy Succeeded). First batch, sent 4 minutes after the DCR change: every
  ASim table and `_Im_*` parser 10/10, nothing lost, but 48 of 80 schema events still also in the catch-all. Read as
  propagation (a DCR change reaches ingestion nodes over minutes) plus a verifier flaw: batches overlapped in time, so
  feed batches now carry their own vendor tag and are counted alone. Clean re-test pending.
- **Phase 12 (native AWSCloudTrail) is blocked on fields, not on the DCR.** QA1's managed CloudTrail parser ends with
  `remove: cloudtrail`, so UserIdentityArn, ErrorCode, ReadOnly, UserIdentityType and EventTypeName never reach a
  destination. Microsoft's AWS rules rely on them. A full-fidelity native route needs either parsers that keep those
  fields or the Sentinel destination carrying event.original for the DCR to map from. (QA1's CloudTrail source is a
  performance feed, 81 million events / 80 GB, and was deliberately not routed to Sentinel.)
- **Phase 14 (one copy) through Abstract: PASSED.** Tagged batch sent 11:15 UTC, 22 minutes after the DCR change:
  80/80 schema events in their ASim tables and returned by `_Im_*`, 0 of them in the catch-all; the 20 events no ASIM
  route takes (catch-all-only and flow) all in the catch-all; DCRLogErrors 0; stored twice 0 of 100. The earlier partial
  result was DCR propagation (batch sent 4 minutes after the change). **Guidance: allow 20 minutes after a DCR change
  before judging it.**
- Full repository test suite after the template changes: 1784 passed, 208 skipped (cloud linters run in CI).
- **Phase 13 (lake-only table) through Abstract: PASSED.** Template redeployed 11:21 UTC with
  lakeTableName=AbstractLake_CL (Auxiliary plan), lakeCategories=['flow'] and the one-copy option; tagged batch 11:41:
  10/10 flow events in AbstractLake_CL (read through /search) and 0 in the catch-all; 80/80 schema events once in their
  ASim tables and returned by `_Im_*`; 10/10 catch-all-only events in the catch-all; DCRLogErrors 0. Every event has
  exactly one home.
