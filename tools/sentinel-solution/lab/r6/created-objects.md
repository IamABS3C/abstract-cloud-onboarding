# Round 6: objects created

The early rows were deleted as they finished. From 20:05 UTC on 2026-12-05, on Matt's instruction, nothing is deleted:
the ACME test bed and what it holds are KEPT (see README.md).

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-05 12:06 | Azure lab subscription | scratch group abs-r6-fb-1205 (workspace abs-r6-fb-ws, data stack abstract-sentinel-data, fallback table proof per mode) | created |
| 2026-12-05 12:20 | Azure lab subscription | storage account abs6fbb9e05c in abs-r6-fb-1205 (private container, the round 6 build for Cloud Shell, read by a 6-hour SAS) | created |
| 2026-12-05 12:2x-13:3x | Azure lab subscription | inside abs-r6-fb-1205: data stack abstract-sentinel-data, content stacks abstract-sentinel-content then abstract-sentinel-content-stack, Sentinel content (rules, workbooks, parser, connector page), one rule edit (Finding description), one explicit rule removal | created / changed in the group |
| 2026-12-05 14:36 | Azure lab subscription | abstract-sentinel uninstall: content stack deleted with its resources, data stack let go; tables AbstractEventLogs_CL and OktaV2_CL read back present (evidence 508) | deleted (content) |
| 2026-12-05 14:42 | Azure lab subscription | scratch group abs-r6-fb-1205 with the workspace, endpoint, rule, tables and storage account | deleted (az group exists: false) |
| 2026-12-05 | Cloud Shell (lab account) | ~/abs6, ~/r6.json and report folders in the ephemeral Cloud Shell sessions | ephemeral, gone with the session |
| 2026-12-05 | QA1, ACME | nothing: no Abstract API object was created in round 6 | none |
| 2026-12-05 14:54 | Azure lab subscription | scratch group abs-r6-final-1205 (final pass: Az PowerShell engine, data stack, automation grant) | created |
| 2026-12-05 15:02 | Azure lab subscription | abs-r6-final-1205 with its workspace, data stack and the Automation Contributor grant (granted, read back, removed by the tool before) | deleted (az group exists: false) |
| 2026-12-05 16:20 | Azure lab subscription | scratch group abs-r6-wif-1205 (read-only what-if for the ARM guide proof after the review fix to main.bicep) | created |
| 2026-12-05 16:21 | Azure lab subscription | scratch group abs-r6-wif-1205 (nothing was deployed in it) | deleted (az group exists: false) |
| 2026-12-05 16:58 | Azure lab subscription | scratch group abs-r6-ws-1205 with workspace abs-r6-disc-ws and Microsoft Sentinel (the workspace the Discovery run reads) | created through the tool |
| 2026-12-05 16:59 | Azure lab subscription | discovery deploy: group abs-r6-disc-1205 (identity, storage, deployment scripts) and the identity's role assignments on abs-r6-ws-1205 | created through the tool |
| 2026-12-05 17:04 | Azure lab subscription | run_r6.sh cli acme: scratch group abs-r6-cli-acme-* (workspace, Sentinel, Key Vault, app registration, intake, parser, rule) | created through the tool |
| 2026-12-05 17:17 | Azure lab subscription | discovery remove: identity role assignments, module records, group abs-r6-disc-1205; then workspace remove: group abs-r6-ws-1205 | deleted through the tool (az group exists: false for both) |
| 2026-12-05 17:19 | ACME (k5ZkaL1zrx) | Abstract destination TXUDaFWj4hkeOSfT8LEU2 'abstract-sentinel-r6-cli-abs-r6-cli-acme-12051704' (inactive), made by run_r6.sh cli acme | created |
| 2026-12-05 | note | The session scratchpad holding the round 6 clone was wiped after 17b0923d. Lost with it: the unpushed test fixes (redone in this commit), evidence 522 to 524 and the merge of main. The scratch groups abs-r6-cli-acme-12051704 and abs-r6-az-qa1-12051751, the ACME destination TXUDaFWj4hkeOSfT8LEU2 and the app registration abs-r6-cli-acme-app survive in Azure and ACME and are cleaned up below. The tuning filter I0KBNGvxMH that the lost Tune at Source run made on ACME was already deleted (DELETE 204; the list went back to the 6 filters there before). | recorded |
| 2026-12-05 19:34-19:42 | Azure lab subscription | run_r6.sh cli acme tests: Sentinel test incidents 13 to 17 in abs-r6-cli-acme-12051704 (incident 17 closed as a false positive for Tune at Source) | created in the group |
| 2026-12-05 19:42 | ACME (k5ZkaL1zrx) | tuning filter fbtvQX3zto 'Sentinel false positive: stop alerting on source address 203.0.113.10' (applied to 0 rules), made by the Abstract-Tune-At-Source test run | created |
| 2026-12-05 19:50 | ACME (k5ZkaL1zrx) | tuning filter fbtvQX3zto | deleted (DELETE 204; list back to the 6 filters there before) |
| 2026-12-05 20:00 | Azure lab subscription | role Key Vault Secrets User for the signed-in lab user on Key Vault abs6cli6985d6 only (to read the ACME key at poller connect time, condition 1 of Matt's approval) | created (goes with the group) |
| 2026-12-05 20:01 | Azure lab subscription | in abs-r6-cli-acme-12051704: DCE abstract-api-dce, DCR Abstract-Api-DCR, tables AbstractInsights_CL, AbstractRules_CL, AbstractVolume_CL, AbstractMttx_CL (connect_api_poller.py, evidence 526) | created |
| 2026-12-05 20:02 | Azure lab subscription | KEY-BEARING: four API poller connections AbstractApiInsightsR6, AbstractApiRulesR6, AbstractApiVolumeR6, AbstractApiMttxR6 on workspace abs-r6-cli-acme-ws. Each holds the ACME API key (read from Key Vault abs6cli6985d6 at connect time, never printed or written). Reason: prove the API connector tables fill. Approved by Matt as a one-time round 6 exception for this scratch workspace only (relayed by the coordinator, 2026-12-05). | created |
| 2026-12-05 20:05 | note | KEPT on Matt's instruction (relayed by the coordinator, 2026-12-05): the group abs-r6-cli-acme-12051704 and everything in it (the poller connector and its four connections, which hold the ACME key, the playbooks, the tables, the Key Vault and its role grant), the app registration abs-r6-cli-acme-app and the ACME destination TXUDaFWj4hkeOSfT8LEU2 are not deleted. No further DELETE calls on ACME, QA1 or Azure in round 6. The QA1 group abs-r6-az-qa1-12051751 is kept on the same instruction. | kept |
| 2026-12-05 20:09 | Azure lab subscription / Entra | run_r6.sh az qa1 build (evidence 530): app registration abs-r6-az-qa1-app with its service principal and a client secret in Key Vault abs6azf3511c; data collection pieces, parser and rule in abs-r6-az-qa1-12051751 | created, kept (no deletes in round 6) |
| 2026-12-05 20:22 | ACME (k5ZkaL1zrx) | destination FMHmoMEX35McnpV81bTwG 'abstract-sentinel-r6-active-acme', ACTIVE, made by abstract install --items destination (evidence 543); its parameters hold the app's client secret | created, KEPT |
| 2026-12-05 20:22 | ACME (k5ZkaL1zrx) | route BgZs2ypfpe: source hwrpS0N8U5kFfFpJg9chV 'Synthetic Scenario Ingest (lab)' (mine) to destination FMHmoMEX35McnpV81bTwG 'abstract-sentinel-r6-active-acme' (Matt's approval, decision 1b) | created, KEPT |
| 2026-12-05 20:26 | Azure lab subscription | scratch group abs-r6-wif2-1205, empty (target of the read-only what-if for the ARM guide proof after the main merge; nothing deployed) | created, KEPT (no deletes in round 6) |
| 2026-12-05 20:50 | ACME (k5ZkaL1zrx) | KEY-BEARING: Abstract API key abstract-sentinel-20261205205040-beedf4 (id iwoxEcFP1-), made by abstract install --items abstract-key-new --key-days 1 (evidence 546); expires about 2026-12-06 20:50 UTC (1 day, the API minimum); value only in Key Vault abs6cli6985d6 secret abstract-api-key-r6-keynew, never printed. Approved by Matt (decision 2). | created, KEPT |
| 2026-12-05 21:1x | Azure lab subscription | KEY-BEARING: secret abstract-api-key (the QA1 API key) in Key Vault abs6azf3511c, group abs-r6-az-qa1-12051751, made by abstract install --items abstract-key on the Az PowerShell engine (evidence 549) | created, KEPT (no deletes in round 6) |
| 2026-12-05 21:1x | QA1 (IXu3wzoGTW) | Sentinel destination plIXFzxKoenV2GpUJ539J, inactive, made by abstract install --items destination on the Az PowerShell engine (evidence 549); no route | created, KEPT |
| 2026-12-05 21:1x | Azure lab subscription | in abs-r6-az-qa1-12051751: the three playbooks, their connector and connections, the automation grant and the two automation rules (off), evidence 550 | created, KEPT |
| 2026-12-05 21:22-21:31 | Azure lab subscription | Sentinel test incidents 1 to 4 in abs-r6-az-qa1-ws (evidence 551; each playbook run got 403 from QA1, so nothing was written to QA1) | created, KEPT |
| 2026-12-05 21:0x-21:3x | Azure lab subscription | in abs-r6-cli-acme-12051704: the option matrix re-ran every item over what exists (evidence 541), and the three ARM what-if runs (547) changed nothing | re-run, KEPT |
| 2026-12-05 21:54 | ACME (k5ZkaL1zrx) | tuning filter 3CKjfXIJeJ 'Sentinel false positive: stop alerting on source address 203.0.113.10', created by the Abstract-Tune-At-Source rerun Matt asked for (evidence 553); created_by Uy0c5wHZ0k, applied to 0 rules (read back from GET /v3/rule-tuning-filters/) | created, KEPT |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | Clean-up approved by Matt (relayed by the coordinator): each item confirmed by a live read (created_by Uy0c5wHZ0k, created this round), one DELETE per call, read back after | started |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | route BgZs2ypfpe (Synthetic Scenario Ingest (lab) to abstract-sentinel-r6-active-acme): DELETE /v1/routes 204; pipeline pMzjJFNakT and the route are gone from the pipeline list | deleted |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | destination FMHmoMEX35McnpV81bTwG 'abstract-sentinel-r6-active-acme': first DELETE 422 (missing vendor_account_id query, request validation only), then 200; GET returns 404 Configuration not found | deleted |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | destination TXUDaFWj4hkeOSfT8LEU2 'abstract-sentinel-r6-cli-abs-r6-cli-acme-12051704': DELETE 200; GET returns 404 | deleted |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | tuning filter 3CKjfXIJeJ (0 rules attached, created_by_user Uy0c5wHZ0k): DELETE 204; the list went from 7 to 6 and no longer holds it | deleted |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | API key iwoxEcFP1- 'abstract-sentinel-20261205205040-beedf4' (owner Uy0c5wHZ0k): DELETE 204; the key list went from 33 to 32 and no longer holds it | deleted |
| 2026-12-05 22:2x | ACME (k5ZkaL1zrx) | NOT deleted, by instruction: source hwrpS0N8U5kFfFpJg9chV 'Synthetic Scenario Ingest (lab)' (2026-08-27, predates round 6, read back active), the seven ASE verdict task records, insight T608WA59Nz, and every rule | kept |
| 2026-12-05 22:3x | Azure lab subscription | scratch group abs-r6-wif2-1205 (confirmed before delete: created 2026-12-05T20:26:30Z, 0 resources, tag purpose=abstract-r6-arm-guide-whatif): az group delete rc 0, az group exists false. The ARM guide test (test_sentinel_arm_guide.py, 12 passed) does not depend on it: the proof file records the what-if result and the test builds the Bicep locally | deleted |
| 2026-12-05 22:1x-22:16 | Azure lab subscription | option matrix batch 5 (evidence 554): discovery deploy --subscription-reader no, discovery report, --action check --log, all exit 0; the Discovery identity, storage account absdiscunkkp3ueo2uoc and deployment scripts went into abs-r6-cli-acme-12051704, with no role grant outside it (read before the delete) | created, then deleted with the group |
| 2026-12-05 22:4x | Azure lab subscription | scratch group abs-r6-cli-acme-12051704 (confirmed before delete: created 2026-12-05T17:05:14Z, tag abstract-created-by=abstract-sentinel-cli, 48 resources; every role grant held by its app and its managed identities was scoped inside it, including the lab user's Key Vault Secrets User grant on the vault): az group delete rc 0, az group exists false | deleted |
| 2026-12-05 22:4x | Azure lab subscription | KEY-BEARING: the four API poller connections AbstractApi{Insights,Rules,Volume,Mttx}R6 read 200 (kind RestApiPoller) before the group delete and ResourceNotFound after it | deleted with the group |
| 2026-12-05 22:4x | Azure lab subscription | KEY-BEARING: Key Vault abs6cli6985d6 (abstract-api-key, abstract-api-key-r6-keynew, the app's client secret) was soft-deleted with the group (purge protection off, scheduled purge 2026-12-12); az keyvault purge rc 0; list-deleted no longer holds it and keyvault show says not found | purged |
| 2026-12-05 22:4x | Entra | app registration abs-r6-cli-acme-app (appId 4e61a4ed-9d9e-4473-a1c8-5071ddb9bac5, created 2026-12-05T17:06:02Z): az ad app delete rc 0; app and service principal reads say it does not exist. Entra keeps a deleted app in deleted items for 30 days; it was not permanently deleted | deleted |
| 2026-12-05 22:4x | Azure lab subscription / Entra / QA1 | KEPT for the QA1 testing, per the coordinator: group abs-r6-az-qa1-12051751, app abs-r6-az-qa1-app, Key Vault abs6azf3511c, QA1 destination plIXFzxKoenV2GpUJ539J | kept |
| 2026-12-05 22:34 | QA1 (IXu3wzoGTW) | HTTP collector source Ca4YvrS5P7OVH3vmQJtRM 'abstract-sentinel-r6 arrival collector (qa1)' (row 5 of the QA1 plan; token generated in-process, never printed) | created, KEPT |
| 2026-12-05 22:34 | QA1 (IXu3wzoGTW) | route 6Aq6AzlUbR: source Ca4YvrS5P7OVH3vmQJtRM (mine) to destination plIXFzxKoenV2GpUJ539J 'abstract-sentinel-r6-az-abs-r6-az-qa1-12051751' (Matt's approval, relayed by the coordinator) | created, KEPT |
| 2026-12-05 22:33 | QA1 (IXu3wzoGTW) | destination plIXFzxKoenV2GpUJ539J (created_by _RRkXAdxhO): PATCH /v2/configurations active=true only (parameters untouched), 200; read back active=true. Matt's approval, relayed by the coordinator | changed to ACTIVE, KEPT |
| 2026-12-05 22:34 | QA1 (IXu3wzoGTW) | HTTP collector source Ca4YvrS5P7OVH3vmQJtRM 'abstract-sentinel-r6 arrival collector (qa1)' (row 5; token generated in-process, never printed). The first POST got 422 (store_raw_event missing), nothing created | created, KEPT |
| 2026-12-05 22:34 | QA1 (IXu3wzoGTW) | route 6Aq6AzlUbR: Ca4YvrS5P7OVH3vmQJtRM to plIXFzxKoenV2GpUJ539J (row 5) | created, KEPT |
| 2026-12-05 22:32-22:36 | Azure lab subscription / Entra | row 1 build (evidence 556): scratch group abs-r6-cli-qa1-12052232 with workspace abs-r6-cli-qa1-ws, Sentinel, Key Vault abs6cliec5673, app registration abs-r6-cli-qa1-app, intake, parser and rule-finding | created through the tool, to be removed by the tool |
| 2026-12-05 22:36 | QA1 (IXu3wzoGTW) | KEY-BEARING: API key RwO2T1UtBh 'abstract-sentinel-20261205223626-6cc225', 1 day (expires 2026-12-06 22:36), stored only in Key Vault abs6cliec5673 (evidence 557) | created through the tool, to be removed by the tool |
| 2026-12-05 22:36 | Entra | client secret on abs-r6-cli-qa1-app added by the first destination attempt, which then failed (Key Vault refused this account a read of the new key, 403). The secret stays on the app until the app goes | created by a failed step |
| 2026-12-05 22:39 | QA1 (IXu3wzoGTW) | destination uc7GjlwCjsHCRn9EI0AqU 'abstract-sentinel-r6-cli-abs-r6-cli-qa1-12052232', inactive, created_by _RRkXAdxhO (rerun with the tenant key for that run only) | created through the tool, to be removed by the tool |
| 2026-12-05 22:36-22:43 | QA1 (IXu3wzoGTW) | allowed networks (Matt's approval, relayed by the coordinator): the full list read first and saved as the rollback copy (evidence 560, 105 entries); POST adds one entry per call (it does not replace the list). Added the 10 outgoing addresses of the Azure Logic Apps managed connector for eastus, which every Abstract call of the three playbooks leaves through, each labelled 'round 6 Sentinel testing': iKrTlBmQ2V 40.71.249.139/32, DWtMCyHyY_ 40.71.249.205/32, GpkA7jJ9SR 40.114.40.132/32, v8AeObvKfu 40.71.11.80/28, IKtDK__-DC 40.71.15.160/27, xgojtQTljw 52.188.157.160/32, vrWX2ocHAK 20.88.153.176/28, AohsKsoedJ 20.88.153.192/27, hMHDyG7lhf 52.151.221.184/32, nc2Dhiyku7 52.151.221.119/32. Read back: 115 entries, all 105 originals present and unchanged | created, KEPT |
| 2026-12-05 22:40-22:43 | Azure lab subscription / QA1 / Entra | row 1 remove (evidence 558), all by the tool: destination uc7GjlwCjsHCRn9EI0AqU (QA1 GET 404), key RwO2T1UtBh (no longer listed), Key Vault abs6cliec5673 (deleted and purged by the tool; list-deleted 0), app abs-r6-cli-qa1-app (not listed, not in Entra deleted items), group abs-r6-cli-qa1-12052232 (exists false) | deleted through the tool |
| 2026-12-06 02:29 | Azure lab subscription / Entra | acme2 build (evidence 568): group abs-r6-cli-acme2-12060229, workspace abs-r6-cli-acme2-ws with Sentinel, Key Vault abs6cli81703f (the ACME key as abstract-api-key; the app's client secret), app abs-r6-cli-acme2-app (6fee5ae1-039c-456f-8952-b4aeb0f558df) and its service principal, intake, vendor-okta, family-csl, content stack, parser and rule-finding pieces | created |
| 2026-12-06 02:56-03:00 | Azure lab subscription | removed by the tool's own commands (evidence 573): parser and rule-finding (content remove), the content stack (uninstall), intake, vendor-okta, family-csl, the endpoint (intake remove, then --action remove --remove rules) | deleted |
| 2026-12-06 03:02 | ACME (k5ZkaL1zrx) | destination abs-r6-armdest-inactive k3qgYmo89yoDW9dPepfug, inactive, from the full template (evidence 574) | created, KEPT |
| 2026-12-06 03:05 | ACME (k5ZkaL1zrx) | destinations abs-r6-armdest-active VRHIbw203vCHEP8uGj2cB and abs-r6-armdest-active-csl 0gANruH7CT8a8Dy0nxlXR, active (evidence 575); ACME active configurations 31 -> 33 of 50 | created, KEPT |
| 2026-12-06 03:02-03:05 | Azure lab subscription | inside abs-r6-cli-acme2-12060229, by the two full-template runs: endpoint abstract-dce, rules abstract-dcr and abstract-dcr-csl, their tables, role grants for the app, the destination script identity | created, KEPT (the kept destinations use them) |
| 2026-12-06 03:07 | ACME / Azure | destination abs-r6-armdest-piece g5MK8zvw2jifjjqAu3hTY (inactive) and the piece's identity and script (evidence 577) | created |
| 2026-12-06 03:08 | Azure lab subscription | the piece's identity, script and two vault role grants, by abstract remove --items abstract-destination (evidence 578) | deleted |
| 2026-12-06 03:09 | ACME (k5ZkaL1zrx) | g5MK8zvw2jifjjqAu3hTY: one DELETE (200), read back 404. The tool's remove of the piece leaves the Abstract configuration (a gap) | deleted |
| 2026-12-06 03:11:27 | Azure lab subscription | role assignment e5cbae72-0aa9-4223-84c1-1aba2eff0ccc: Monitoring Metrics Publisher for my lab user on abs-r6-cli-acme2-12060229/abstract-dcr only (row 4 synthetic finding rows; Matt's approval relayed 2026-12-06) | created, to remove in clean-up |
| 2026-12-06 03:4x | ACME / Azure | throwaway destination abs-r6-armdest-piece2 n97SuyOZMl0P8GV9JLYBc (inactive) and the piece's identity and script (evidence 583) | created |
| 2026-12-06 03:5x | ACME / Azure | the same, by the tool's own abstract remove --items abstract-destination (the fix): the Abstract configuration by its recorded id, read back 404 at 03:51:13Z, and the Azure side | deleted |
| 2026-12-06 03:52:29 | Azure lab subscription | 3 synthetic Abstract finding rows (marker abs-r6-row4-5f769669, insight 7UC6Ef8Pc9) into abs-r6-cli-acme2-ws through abstract-dcr; read back 3 in ASimAlertEventLogs at 03:57:31Z | posted (data in the scratch workspace) |
| 2026-12-06 05:41 | Azure lab subscription | switched on in abs-r6-cli-acme2-ws only (Matt's approval relayed): analytics rule Abstract Security - Finding (39247486-...), automation rules Run ASTRO Verdict and Tune at source | changed |
| 2026-12-06 05:44:45 | Azure lab subscription | automation rule Abstract Security - Label Abstract incidents (d3e4f5a6-7182-5c9d-0e1f-2a3b4c5d6e7f), on, in abs-r6-cli-acme2-ws: the full template's own definition put with az rest (the content item would have switched rule-finding back off mid row 4); to see it label the row 4 incident | created |
| 2026-12-06 06:14:04 | Azure lab subscription | 3 fresh synthetic finding rows (marker abs-r6-row4-482e9d7d, insight 7UC6Ef8Pc9) into abs-r6-cli-acme2-ws | posted |
| 2026-12-06 06:14:24-32 | Azure lab subscription | rule-finding switched off and on to force its run (the incident was forced, not waited for) | changed |
| 2026-12-06 06:15:42 | Azure lab subscription | Sentinel incident 1 (3fb83a93-f631-4ce4-85c0-fc88040e770c), raised by rule-finding; closed once at 06:16:55 as FalsePositive (evidence 585) | created, closed, kept in the workspace |
| 2026-12-06 06:15:50 | ACME (k5ZkaL1zrx) | one ASTRO verdict workflow run for insight 7UC6Ef8Pc9, started by the Abstract-Verdict playbook (Start_verdict_workflow); no other ACME write by Verdict or Tune; ACME tuning filters 6 before and after (Tune found no SrcIpAddr) | ran |
| 2026-12-06 06:18-06:19 | Azure lab subscription | a2-cleanup (evidence 587): the two automation rules and the automation grant (role assignment 184fce7f-e11f-4dd1-b573-cbfb6b7a4371), the three playbooks and the API connector, by the tool's own playbooks remove | deleted |
| 2026-12-06 06:19 | Azure lab subscription | the ACME key secret abstract-api-key in abs6cli81703f: abstract remove --items abstract-key refused, HTTP 403 (my user has no data-plane role on the vault; no role was granted). The secret stays in that scratch vault | NOT removed |
| 2026-12-06 06:21:02 | Azure lab subscription | role assignment e5cbae72-0aa9-4223-84c1-1aba2eff0ccc (my lab user, Monitoring Metrics Publisher on abstract-dcr) deleted; read back absent | deleted |
| 2026-12-06 06:21 | Azure lab subscription | switched off in abs-r6-cli-acme2-ws: rule-finding (39247486-...) and the Label automation rule (d3e4f5a6-...); both left in place, off | changed |
| 2026-12-06 06:5x | Azure lab subscription | RESTORED by the tool's own installs (evidence 588; Matt did not want the setup removed, a2-cleanup went against that): playbook connector and the three playbooks with their connections and role grants, the automation grant, the Verdict and Tune automation rules | created again, KEPT |
| 2026-12-06 06:57:08 | Azure lab subscription | switched on again: rule-finding, the Label rule and the Verdict and Tune automation rules (the state at the time of the test) | changed, KEPT on |
| 2026-12-06 06:58:02 | Azure lab subscription / ACME | incident 2 raised by rule-finding on enable (rows of 06:14Z still in its lookback); Verdict ran on it at 06:58:09 (a second ASTRO verdict run on ACME for 7UC6Ef8Pc9). Left open; Tune not fired | created, kept |
| 2026-12-06 06:58:51 | Azure lab subscription / ACME | playbooks test --playbook Abstract-Enrich-Incident (evidence 589): test incident 3, Enrich Succeeded (Search_Abstract_events read ACME), the tool closed its test incident; Tune did not run (0 runs), ACME tuning filters still 6 | created, closed |

## On this Mac, outside the repo (to delete by hand)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-06 02:39 | ~/.local/share/powershell/Modules/AbstractSentinel/1.1.1 | the update test's install (evidence 570): this build labelled 1.1.1; the folder AbstractSentinel did not exist before. While it is there, Import-Module AbstractSentinel loads it | removed by Matt; read back absent 2026-12-06 02:48 UTC |
| 2026-12-06 02:38 | ~/.cache/abs-r6-update-test | the first try of the update test (base copy, logs; no key) | removed by Matt; read back absent 2026-12-06 02:48 UTC |

## Temporary client secrets (Defender row, Matt's approval relayed 2026-12-06)

| app | keyId | added (UTC) | lifetime | removed (UTC) | read back |
|---|---|---|---|---|---|
| abs-r6-cli-acme2-app (6fee5ae1-039c-456f-8952-b4aeb0f558df) | 563945cd-1258-46cb-9430-7340e3f5858c | 2026-12-06T02:50:02 | 1 hour (to 03:50:01) | 2026-12-06T02:52:12 (removePassword) | keyId absent from passwordCredentials |

Held in memory only and passed to one run as AZURE_CLIENT_SECRET; never printed or written (evidence 571).

## QA1 allowed networks added in round 6 (removed 2026-12-05)

Rollback copy of the list before any change: [evidence 560](../evidence/560-r6-qa1-allowlist-before.json) (105 entries, read 2026-12-05 22:3x UTC). POST /v1/instance-allowed-networks/ adds one entry and leaves the others alone; each entry below is removed by its id with DELETE /v1/instance-allowed-networks/{id}. **All 16 were deleted on 2026-12-05 between about 23:05 and 23:23 UTC, on Matt's word relayed by the coordinator: one DELETE each (all 204), each followed by a read-back showing it gone.** Final read-back 23:23 UTC: 106 entries, being the 105 originals of evidence 560 (all present) plus 1Z6KDbYul6 (100.50.5.212/32, not mine, left alone). 0.0.0.0/0 was never added to QA1, so it was never live there. Needed by: rows 3 and 4 of the QA1 plan (the three Sentinel playbooks and the automation rules calling QA1 from Azure); every Abstract call of those playbooks goes out through the Azure Logic Apps managed connector for eastus.

| id | address | label | added (UTC) | needed by |
|---|---|---|---|---|
| iKrTlBmQ2V | 40.71.249.139/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:36:49 | playbook calls from Azure (rows 3 and 4) |
| DWtMCyHyY_ | 40.71.249.205/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:37:32 | playbook calls from Azure (rows 3 and 4) |
| GpkA7jJ9SR | 40.114.40.132/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:38:22 | playbook calls from Azure (rows 3 and 4) |
| v8AeObvKfu | 40.71.11.80/28 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:39:06 | playbook calls from Azure (rows 3 and 4) |
| IKtDK__-DC | 40.71.15.160/27 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:39:54 | playbook calls from Azure (rows 3 and 4) |
| xgojtQTljw | 52.188.157.160/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:40:37 | playbook calls from Azure (rows 3 and 4) |
| vrWX2ocHAK | 20.88.153.176/28 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:41:19 | playbook calls from Azure (rows 3 and 4) |
| AohsKsoedJ | 20.88.153.192/27 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:42:02 | playbook calls from Azure (rows 3 and 4) |
| hMHDyG7lhf | 52.151.221.184/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:42:49 | playbook calls from Azure (rows 3 and 4) |
| nc2Dhiyku7 | 52.151.221.119/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (abstract-sentinel playbooks), added 2026-12-05 | 2026-12-05T22:43:34 | playbook calls from Azure (rows 3 and 4) |
| Vd3_VejHLm | 20.62.210.48/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:48:31 | playbook calls from Azure (rows 3 and 4) |
| nJmpH-CirP | 40.71.193.203/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:49:15 | playbook calls from Azure (rows 3 and 4) |
| lwyFRKpWMv | 52.151.217.66/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:49:59 | playbook calls from Azure (rows 3 and 4) |
| q9yuvso3zn | 52.151.217.109/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:50:41 | playbook calls from Azure (rows 3 and 4) |
| onKvUtqHtW | 52.151.220.217/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:51:24 | playbook calls from Azure (rows 3 and 4) |
| g2s7Y-NX3I | 104.41.132.180/32 | round 6 Sentinel testing: Azure Logic Apps managed connector, eastus (AzureConnectors.EastUS service tag), added 2026-12-05 | 2026-12-05T22:52:30 | playbook calls from Azure (rows 3 and 4) |

Not added by me and not touched: 1Z6KDbYul6 100.50.5.212/32, created 2026-12-05T22:52:48Z under the same QA1 user (_RRkXAdxhO) while my adds were running; none of my calls sent that address.

| 2026-12-05 22:45-22:57 | Azure lab subscription | Sentinel test incidents 5 and 6 in abs-r6-az-qa1-ws from the Enrich playbook tests (evidence 564, 565; the tool closed each and deleted its test rule). Both runs got the nginx 403 from QA1 in Search_Abstract_events, the second after all 16 connector entries were in the allowed networks | created, closed, KEPT |

## ACME allowed networks added in round 6 (to remove on Matt's word)

Rollback copy of the list before any change: [evidence 566](../evidence/566-r6-acme-allowlist-before.json) (15 entries, read 2026-12-05 23:1x UTC). The single POST of 0.0.0.0/0 ("TEMPORARY round 6 Sentinel testing, remove after") was refused by this session's permission check before any request was sent, so nothing has been added to ACME and the list is unchanged at 15 entries. It waits on Matt.

## Kept to validate and show

| tenant | id | name | active | Data Collection Rule (immutable id) and workspace | how to check it works |
|---|---|---|---|---|---|
| ACME k5ZkaL1zrx | VRHIbw203vCHEP8uGj2cB | abs-r6-armdest-active | yes | abstract-dcr (dcr-962e059727ea4da5ad95c3a73e381b82), stream Custom-AbstractEventLogs_CL, workspace abs-r6-cli-acme2-ws in abs-r6-cli-acme2-12060229 | route an ACME source to it, then in the workspace: AbstractEventLogs_CL (and ASimAlertEventLogs for findings) shows the rows within minutes |
| ACME k5ZkaL1zrx | 0gANruH7CT8a8Dy0nxlXR | abs-r6-armdest-active-csl | yes | abstract-dcr-csl (dcr-96219c1cd13c4f2b9b8b7f444c7858a2), same workspace | route CEF events to it: CommonSecurityLog shows them |
| ACME k5ZkaL1zrx | k3qgYmo89yoDW9dPepfug | abs-r6-armdest-inactive | no | abstract-dcr (dcr-962e059727ea4da5ad95c3a73e381b82), same workspace | GET /v2/configurations/k3qgYmo89yoDW9dPepfug: active false, verified at creation (evidence 574, read back 576) |
| QA1 IXu3wzoGTW | plIXFzxKoenV2GpUJ539J | abstract-sentinel-r6-az-abs-r6-az-qa1-12051751 | yes | the rule of group abs-r6-az-qa1-12051751, workspace abs-r6-az-qa1-ws; fed by collector Ca4YvrS5P7OVH3vmQJtRM through route 6Aq6AzlUbR | post one event to the collector, then AbstractEventLogs_CL in abs-r6-az-qa1-ws shows it (proven, evidence 559) |

Also kept in abs-r6-cli-acme2-ws, on and working (restored 06:5x, evidence 588, proven by one Enrich run, 589): playbooks Abstract-Enrich-Incident, Abstract-Verdict and Abstract-Tune-At-Source with their connector, connections and role grants; the automation grant; automation rules Run ASTRO Verdict, Tune at source and Label Abstract incidents (all on); analytics rule Abstract Security - Finding (on); the ACME key abstract-api-key in abs6cli81703f (never removed); incidents 1 (closed), 2 (open) and 3 (closed test).

The Azure side kept with them: group abs-r6-cli-acme2-12060229 (workspace, endpoint, both rules, tables, the app abs-r6-cli-acme2-app and its client secret in abs6cli81703f, which the ACME destinations sign in with) and group abs-r6-az-qa1-12051751 with abs-r6-az-qa1-app. Removing either app or its secret breaks its destinations.

## Round 7 template deployment proof (pushed commit 41487ebc), kept until the coordinator says

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-07 16:37 | Azure lab subscription | scratch group abs-r7-deploy-12071637 (eastus) | created, KEPT |
| 2026-12-07 16:37 | Entra | throwaway app abs-r7-deploy-app-12071637 (0176b580-e324-45ac-937e-5c4689a1277c) and its service principal 1b198592-2e3a-41c9-a14c-3c84f421ad6b, no client secret at creation | created, KEPT |
| 2026-12-07 16:38:08 | Azure lab subscription | role assignment d7c15d4e-7f1f-4a7f-bd6c-a11f0fec9c3f: Microsoft Sentinel Automation Contributor for Azure Security Insights on that group (the template's documented step before deployPlaybookAutomationRules) | created, KEPT |
| 2026-12-07 16:48-17:17 | Azure lab subscription | in abs-r7-deploy-12071637: workspace abs-r7-deploy-ws-12071637 and the full template 41487ebc, deployed three times (1 failed in the table wait, evidence 590; 2 and 3 succeeded; 104 of 104 resources) | created, KEPT |
| 2026-12-07 17:15:46 | Entra | temporary client secret 5937acae-62be-4836-91a0-90ac4af050fd on abs-r7-deploy-app-12071637 (1 hour, memory only, for the three test rows) | created, removed in the same run, read back absent |
| 2026-12-07 17:19 | Azure lab subscription / Entra | fresh runs of the fixed template e614c24c: groups abs-r7-deploy-12071719-1, -2, -3, each with its own workspace abs-r7-deploy-ws-12071719-N and app abs-r7-deploy-app-12071719-N (4d6cc7bb-..., 06417681-..., af416fa1-...) | created, KEPT |
| 2026-12-07 17:19:57 | Azure lab subscription | role assignment 7852468a-1512-4c10-806b-dbf9da609837: Microsoft Sentinel Automation Contributor for Azure Security Insights on abs-r7-deploy-12071719-3 (run 3, the control); runs 1 and 2 let the template make it | created, KEPT |
| 2026-12-07 17:21-17:40 | Azure lab subscription | the fixed template deployed once into each of the three fresh groups, all Succeeded, with 11 Content hub solutions each (evidence 592, 593, 594); 591 holds deployments 2 and 3 of 41487ebc | created, KEPT |
| 2026-12-07 17:41-17:49 | Azure lab subscription / Entra | abs-r7-deploy-12071719-1: fixed template redeployed over the top (Succeeded, 108 of 108); temporary client secret 380ea0eb-531b-44d7-aece-edb4fc7da278 on its app, memory only, removed and read back absent; three test rows in AbstractEventLogs_CL (evidence 595) | secret removed; rows KEPT |

## Portal Connect test of the published API connector (Matt's approval, relayed 2026-12-07; the group goes when the test is done)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-07 21:54-21:56 | Azure lab subscription | scratch group abs-r8-connect-12072154, workspace abs-r8-connect-ws-12072154 with Sentinel, and the published api-connector template (absec-destinations ce40a614a2c1, sha256 35553f0d..., identical to abstract-cloud-onboarding e31e6890); no Abstract key in the deployment | created, to delete after the test |
| 2026-12-07 | Azure lab subscription | abs-r8-connect-12072154 with its workspace and pollers, after the Connect test; read back absent by me at 23:07 UTC | deleted by the coordinator |

## Fresh install of the PR #111 template (head 91ceaec3, sha256 c94c5d8f...)

| when (UTC) | where | object | status |
|---|---|---|---|
| 2026-12-07 23:07 | Azure lab subscription / Entra | group abs-r7-deploy-12072307-4 with workspace abs-r7-deploy-ws-12072307-4, and throwaway app abs-r7-deploy-app-12072307-4 (dbebdf0e-695e-40fe-8e24-cde8205ad464, service principal 0b21e049-a281-4666-931a-0bbe40e4705c), no client secret; no Abstract key | created, deleted |
| 2026-12-07 23:08-23:21 | Azure lab subscription | in that group, the PR #111 template deployed twice: Succeeded in 10 min 29 s, then over the top in 1 min 18 s; 108 of 108 both times; the stored API connector template names its rule Abstract-Api-DCR (evidence 609) | created, deleted with the group |
| 2026-12-07 23:22:49-23:25:09 | Azure lab subscription | group abs-r7-deploy-12072307-4: one az group delete; az group exists false | deleted |
| 2026-12-07 23:25:13 | Entra | app abs-r7-deploy-app-12072307-4 (dbebdf0e-...): one az ad app delete; the app and its service principal 0b21e049-... both read back "does not exist" (the app stays in Entra's deleted items for 30 days) | deleted |
