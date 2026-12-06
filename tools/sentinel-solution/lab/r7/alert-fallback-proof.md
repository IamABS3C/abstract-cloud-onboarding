# Playbook alert fallback: lab proof

Measured on 2026-12-05 and 06 (UTC) in the scratch group `abs-r7-fallback-1205` of the lab subscription. Azure only: nothing was created on ACME or QA1, and no key was used. The vault secret is a placeholder. Each playbook's later Abstract call fails, because the key is a placeholder. That step is not counted. The captures are `capture_run.py` output in `evidence/`; inputs to the Abstract calls are secure and were not read.

The test bed:
- Log Analytics workspace `abs-r7-fb-ws` with Microsoft Sentinel.
- The Verdict, Enrich and Tune at source playbook pieces, built from this branch. Each piece granted its playbook Microsoft Sentinel Responder on the workspace, and no other role.
- One scheduled rule with custom details `AbstractInsightId=r7fbInsigh` and `SrcIpAddr=203.0.113.7`, and IP and Host entities.
- One automation rule that runs Verdict and Enrich on every new incident.

## 1. The re-read works with Microsoft Sentinel Responder

| Run | Trigger alerts | Re-reads (`POST …/alerts`, HTTP status, alerts) | Alert entity read | Value the playbook read |
|---|---|---|---|---|
| Verdict on `r7fb-late-0002`; the alert was attached about 40 s after the start (evidence 602, two runs: runPlaybook and the automation rule) | 0 | 200 with 0 alerts, then 200 with 1 | `GET …/entities/{systemAlertId}` returned 200 with the custom details | `AbstractInsightId` = `r7fbInsigh` |
| Tune at source on `r7fb-late-0003`, closed as FalsePositive, alert attached late (evidence 602) | 0 | 200 with 0, then 200 with 1 | 200, with the custom details | `SrcIpAddr` = `203.0.113.7` |
| Enrich on `r7fb-late-0004`, alert attached late (evidence 602) | 0 | 200 with 1 | not used by Enrich; then `POST …/entities` returned 200 with 2 entities (Ip, Host) | the search ran on those entities (the Abstract call itself is not counted) |
| Verdict on `r7fb-manual-0001`, which never has an alert (evidence 599) | 0 | 200 with 0, six times, about 128 s | not reached | none; the "no AbstractInsightId" comment ran and the run Succeeded |
| Enrich on `r7fb-manual-0001` (evidence 599) | 0 | 200 with 0, six times, about 129 s; `POST …/entities` returned 200 with 0 | not reached | none; the "no entities" comment ran and the run Succeeded |

The Responder role is enough for all three calls: `POST incidents/{id}/alerts`, `POST incidents/{id}/entities` and `GET entities/{systemAlertId}`. No other role was granted.

## 2. The ARM alert shape (fixed from the capture)

- The incident's alert list (`POST …/alerts`, evidence `599-arm-incident-alerts.json`) has **no custom details**. Its `additionalData` holds `DetectionSource`, `OriginalProductComponentName`, `OriginalProductName` and `Search Query Results Overall Count`, and nothing else. Reading the first build's path from this list would have given an empty insight id every time.
- The same alert read as a SecurityAlert entity (`599-arm-alert-entity.json`) has `properties.additionalData['Custom Details']`. That is the path the trigger uses, and the path `alert_detail()` reads. Setting `Alerts` from this entity is the fix (commit ac08681b).
- `entities/{systemAlertId}` answers **Forbidden on api-version 2024-03-01** and 200 on 2024-01-01-preview (`599-arm-alert-entity-2024-03-01.txt`). This was measured as the signed-in lab user; the playbooks then got 200 on the preview version. The playbooks use the preview version.
- The incident's entity list returns `{entities: [...], metaData: [...]}`, with each entity in the same `kind` and `properties` shape as the trigger's `relatedEntities` (`599-arm-incident-entities.json`).

## 3. With alerts present, nothing changes and nothing waits

There were 10 runs with the alert in the trigger: 5 for Verdict and 5 for Enrich, from the automation rule and from runPlaybook (evidence 600 run2, and 601). In every one:
- `Read_alerts_again`, `List_incident_alerts` and `Alerts_missing` / `No_entities` were Skipped.
- `Get_Abstract_insight_id` read `r7fbInsigh` straight from the trigger.
- The whole run took 1.9 to 2.5 s, up to the Abstract call.

In these runs, the automation rule always delivered the alert: 0 empty-alert starts out of 5 rule incidents. The empty case was produced by starting a playbook on an incident before its alert was attached.

## Not covered

- Round 6's measured case, where Sentinel itself starts a playbook before the alert is linked, did not occur here. The late-attach runs reproduce what the playbook sees in that case: a trigger with no alerts, then the alert on a later read.
