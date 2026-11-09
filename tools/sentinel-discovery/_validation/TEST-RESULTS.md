# Test results: Sentinel inventory kit 1.1.0 (2026-11-02)

Every layer was run on 2026-11-02 from macOS, PowerShell 7.6.2, Azure CLI 2.x. Live runs were read-only against two lab
workspaces in Abstract's own test subscription (never a customer): workspace A is a plain Sentinel destination workspace,
workspace B has the Abstract content pack installed (functions, hunting queries, rules, workbooks).

| Layer | Command | Result |
|---|---|---|
| Offline script test (stub `az`, Learn REST samples + labelled synthetic data; scenarios happy, Windows URL params, permission denied) | `pwsh -NoProfile -File _validation/run-tests.ps1` | 341 passed, 0 failed |
| Static checks (workbook against Microsoft's workbook schema; script, `queries.kql` and workbook carry identical KQL; every column documented on Learn; Resource Graph types; no write verbs) | `python3 -I _validation/check_kql.py` | 205 passed, 0 failed |
| Report logic unit tests (`assess.py`: dependencies through parsers, UEBA, writability, routes, prices) | `python3 -m pytest -q report/test_assess.py` | 19 passed |
| Every query in `queries.kql` (A1-A10 Log Analytics, B1-B7 Resource Graph), every `az rest` command in section C, and every workbook query, run live on workspace A | `python3 -I _validation/run_live.py <sub> <rg> <ws> <out.json>` | 52 of 52 ran without error |
| All 18 table-profile queries run live on workspace A (validates the KQL against a real schema; those tables were empty there) | ad hoc, results in `live-run-v1.1/profile-kql-live.json` | 18 of 18 accepted |
| Full script, workspace A | `Get-SentinelInventory.ps1 ...` | 36 of 36 areas ok, 0 read errors, 39 Azure calls |
| Full script, workspace B | `Get-SentinelInventory.ps1 ...` | 36 of 36 areas ok, 0 read errors, 38 Azure calls |
| Discovery workbook from both live zips, recalculated in LibreOffice | `report/build_discovery_report.py <zip> --customer ...` | built; no formula errors |

## Real and seeded data (kit-test lab workspace, 2026-11-02)

The kit-test workspace has a real Azure Monitor Agent collection path (rsyslog, AMA, a DCR into Sentinel) plus Heartbeat
and SentinelHealth. The CEF and Syslog "devices" it carries (Fortinet FortiGate and FortiSASE, F5 BIG-IP ASM, Cisco ASA,
Meraki, a DNS server) are SIMULATED by /usr/local/bin/abskit-gen.py on the collector VM, every minute; only the
collector's own system logs are real. `seed/` added
77,000 synthetic events and Sentinel content that uses every dependency path.

| Check | Result |
|---|---|
| Kit run before seeding (real collection path, simulated devices) | 36/36 areas ok, 0 read errors; 6 CEF device rows, 4 Syslog hosts, 1 agent, 2 connector health rows |
| Seeded rows sent versus landed, 7 tables (`seed/verify_seed.py`) | 77,000 / 77,000, 0 DCRLogErrors |
| Seeded content created (`seed/seed_content.py`) | 12 / 12 |
| Kit run after seeding | 36/36 areas ok, 0 read errors; 10 rules, 44 functions, 56 content-map rows, watchlist, automation rule, summary rule, data export |
| Dependency resolution (`report/assess.py`) on that run | direct, workspace-parser, built-in ASIM, watchlist, hunting and summary-rule paths all resolved to their tables |

Pending a run after 00:00 UTC on 2026-11-03: seeded table volume, cost, routes and table breakdowns (Usage counts
complete UTC days), and rule health for the seeded rules.

## Defects the live runs found, all fixed and covered by a test

1. `Microsoft.SecurityInsights/settings` is documented at GA 2025-09-01 but Azure rejects it (NoRegisteredProviderFound): read with the preview pin. `queries.kql` C8 carried the same wrong version until `run_live.py` failed on it.
2. A table named later in a multi-line `let x = union a, T |` list was classed text-only (live Okta parser).
3. A table right after `{` in a `let f = (...) { T | ... }` body was classed text-only, and a parser that wraps itself (`let imDns = ...; imDns`) listed itself as a dependency (live content-pack parser).
4. A URL inside a KQL string (`"https://..."`) was read as a `//` comment and hid every table after it.

## Not yet exercised with real volume

The lab workspaces hold almost no data, so these ran without error but returned no rows to check against: commitment-tier
pricing, `benefits_used.csv` with a benefit, `table_profile.csv` with real volume (one custom table profiled: 1,054 events),
UEBA with data sources, and workbook text from workbooks other than Abstract's own. The workbook JSON has been schema-checked
and every query in it run live, but it has not been imported into the Sentinel portal and rendered.
