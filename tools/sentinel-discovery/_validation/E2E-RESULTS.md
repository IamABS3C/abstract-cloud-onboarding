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
