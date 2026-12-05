# Next phase: cost story depth (planned 2026-12-05, moved out of round 5)

Matt moved this scope to the next phase on 2026-12-05. What round 5 already ships is listed first, so nobody rebuilds it.

## Already built in round 5 (Cost & Value workbook, `compare.py`), proven on lab data

- **Duplicate data tab** (`c-dup-within`, `c-dup-pairs`, `c-dup-azure`, `c-dup-alerts`, `c-dup-portal`).
  - Exact copies inside one table, hashed per row over the last hour that holds data. Positive control: one captured volume
    point posted twice was reported as exactly 1 extra copy (evidence 355, 357); the lab workspace shows 0 in 23 tables (356).
  - Overlapping pairs over one day, matched on computer + event id + second, operation + user + minute, or the CEF key:
    SecurityEvent and WindowsEvent, SecurityEvent and ASimAuthenticationEventLogs, CommonSecurityLog twice, CEF in Syslog,
    hosts in SecurityEvent and DeviceProcessEvents, OfficeActivity and CloudAppEvents. Each row says whether both tables hold
    data, so a 0 is read correctly.
  - AzureDiagnostics categories next to resource-specific tables; alerts from more than one provider for the same activity;
    incidents by provider (Defender portal or not).
- **Routing options** per source family, **commitment tier** comparison and **four scenarios** with a phased plan, every
  number labelled Measured or Modelled.
- **Microsoft billing facts** in `tools/sentinel-solution/content/workbooks/facts/assessment-facts.json`, each with a
  learn.microsoft.com URL, page date and retrieval date (2026-12-05).

## Still to do

1. **Duplication with a positive control per pair.** Only the exact-copy detector has one. Each pair needs a workspace that
   really receives both copies (for example SecurityEvent through the Azure Monitor Agent and WindowsEvent through a second
   DCR on the same host) before its 0 means "no overlap". GB and cost per overlapping pair need `_BilledSize` of the matched
   rows, not the second table's whole volume.
2. **Defender XDR raw tables twice.** Device*, Email*, Identity* and CloudAppEvents through the Defender XDR connector and
   the same activity through another connector or AMA. Needs a tenant with Defender data; the lab has none.
3. **Alert and incident duplication in the unified portal.** Count what the Defender portal already correlates (alerts per
   incident, incidents merged) against what still lands twice (the same alert in two incidents, measured in `d-dup-incidents`).
4. **Benefits.** The Microsoft 365 E5/A5/F5/G5 data grant amount: no fetched Learn page states it (facts file,
   `microsoft_not_provable`). Fetch the offer page, cite it, then price it. Read the benefit actually applied from the
   `Operation` table (the inventory kit already reads `benefits_used.csv`).
5. **Routing per data type**, not per family: each major table with the analytics rules, hunting queries, UEBA settings
   and Defender features that read it (`compare.py` already counts enabled rules per family from the rule queries; extend it to
   tables and to the data lake tier where onboarded).
6. **Scenarios with Abstract capabilities cited.** Inline detections, routing by condition, reduction, storage and
   automation must be cited from INTEGRATION-INDEX.md or customer-hosted-co-managed.md before a scenario may rely on them.
   Not provable from those files today (listed in the facts file under `abstract_not_provable`): reduction and conditional
   routing before ingest, forwarding after triage by severity, CMDB lookups, models, SOC automation beyond the two action
   integrations. The measured `Data Reduction` series from the API connector needs its meaning confirmed by Abstract before
   any rate is computed from it (on ACME its total was larger than `Data Volume`).
7. **Scenario 4 per step**: the measured volume per step and the exact rules and automations to move first, from the
   portability counts (`compare.py` `phased`), per table rather than per family.
