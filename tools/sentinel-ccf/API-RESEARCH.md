# Abstract API facts for the Sentinel API connector (CCF RestApiPoller)

Research of 2026-12-05 for `api_connector.py` on branch `sentinel-round5`. Read-only: GET calls only, on ACME
(`k5ZkaL1zrx`, prod) and QA1 (`IXu3wzoGTW`). Every statement carries one label:

- **measured**: a call made today, result quoted.
- **documented**: a written source, linked.
- **inferred**: reasoned from measured or documented facts, not tested.

Probe scripts and raw outputs: `/private/tmp/claude-501/-Users-mherbert--claude/0f35a728-55c3-471c-b7d6-e71028adc4d9/scratchpad/apiresearch/`
(scratchpad, not durable).

## Sources checked

| Source | Result |
|---|---|
| Merged spec `Abstracts APIPhany/openapi/openapi.complete.json` | Read for `/v1/insights/`, `/v2/rules/`, `/v3/rules/`, `/v2/rules/metrics`, `/v3/rules/mitre`, `/v1/dashboard/metrics`, `/v2` and `/v3/pipelines/metrics/`. |
| Captured docs page `docs/platform-docs/api-reference__guides__getting-started.md` (QA1 docs, captured 2026-09-13) | Its pagination section is wrong for these endpoints (see question 1). |
| `docs/api-field-guide.md`, `docs/DOC-SPEC-RECONCILIATION.md` | Pagination differs per endpoint family; already flagged against the docs page. |
| Memory (`feedback-verify-tenant-before-report`, `reference-insight-storms-two-defects`, `project-yum-brands-cs`, `reference-api-truncated-reads-silent-zero`) and `session-search.py` | Prior measurements on dashboard metrics, insight paging and `/v3/rules/mitre`. |
| Linear (search: pagination, total_count, sorting, insights, dashboard metrics, reduction) | Tickets listed under question 5. None covers these API endpoints' paging. |
| Notion | **Not searched.** The claude.ai Notion connector is not available in this session (`notion-search` does not load), and Composio's Notion toolkit has no active connection. Either needs authorising in claude.ai connector settings. The spec's curated text is already sourced from the Notion "Abstract API Endpoints DB". |
| docs.abstractsecurity.app (live, login-gated) | **Not read.** The only browser with a debugging port is 9335 (Azure lab: portal.azure.com and security.microsoft.com tabs). Port 9333 is not running. No Abstract-signed-in browser was found. The captured copy above was used instead. |
| Microsoft Learn, CCF RestApiPoller reference | Fetched 2026-12-05: <https://learn.microsoft.com/en-us/azure/sentinel/data-connector-connection-rules-reference> (page `updated_at` 2026-08-11, `ms.date` 2024-09-30). |
| Published CCF connectors, `Azure/Azure-Sentinel` on GitHub | Read 2026-12-05 for real `CountBasedPaging` blocks. |

## 1. Pagination contract

### `GET /v1/insights/`

- Parameters `page_number` and `page_size`. No offset, cursor or next link. **documented** (spec: `page_number` integer,
  `exclusiveMinimum: 0`, default 1; `page_size` integer, `maximum: 1000`, default 10).
- `page_number` is **1-based**. `page_number=0` returns 422 `"Input should be greater than 0"`; no `page_number` returns the
  same ids as `page_number=1`. **measured** (ACME and QA1).
- Maximum `page_size` is **1000**. `page_size=1001` returns 422 `"Input should be less than or equal to 1000"`. **measured**
- Response: `{"insights": [...], "metadata": {"total_count", "page_size", "page_number"}}`. No page count, no
  has-next flag, no `Link` header. **documented** (schema `PaginationInfo`) and **measured** (no `Link` header).
- Totals today: ACME 451 insights, QA1 54,305. **measured**. On ACME `page_size=1000` returns all 451 in one call.
- Time filter: only `created_date` (a list of UTC days). No `updated_at`/since filter. `sort` takes a field with an
  optional `-` for descending; `-updated_at`, `-created_at`, `created_at`, `updated_at` all work. **documented** and
  **measured**.
- Sort stability:
  - ACME: full walks at page sizes 50 and 7 with `sort=-updated_at`, `-created_at`, `created_at` and the default each
    returned 451 rows, 451 distinct. ACME has no null `updated_at` and no ties. **measured**
  - QA1: `sort=-updated_at` is **not** stable. Insights never updated have `updated_at: null`, and they sort **first**
    in descending order with no tie-breaker. 12 pages of 5 returned 60 rows but 44 distinct; pages 1 to 8 are all
    `NULL` and reshuffle between calls. `sort=-created_at` pages 1 and 2 had no overlap. **measured**
  - The 38 null rows on QA1 are old: created 2026-03-31 to 2026-07-02, 37 open and 1 closed. Rows created since carry
    an `updated_at` (the newest after the nulls was minutes old). QA1 insights have no `created_at` ties in the newest
    1000. **measured**
  - Effect on the connector as shipped (`sort=-updated_at`, `page_size=200`): on such a tenant the null rows take the
    first slots of every poll (38 of 200 on QA1) and are re-sent every 15 minutes. The ASIM flow drops them, because
    `todatetime(updated_at) > now() - 20m` is false for null (`api_connector.py` line 104), so they never reach
    `ASimAlertEventLogs`; new insights are not affected because they have an `updated_at`. **inferred**
  - Appending events to an insight does not bump `updated_at` (memory `reference-insight-storms-two-defects`,
    OceanFirst 2026-10-28). The `-updated_at` poll therefore misses insights that only gained events. **documented (memory)**

### `GET /v3/rules/` (and `/v2/rules/`)

- Parameters `page_number` (1-based, `exclusiveMinimum: 0`, default 1) and `page_size` (default 20, **no maximum in the
  spec**). **documented**
- `page_number=0` returns 422; no `page_number` equals page 1. **measured**
- `page_size` 1000, 1001, 2000 and 5000 all return 200 with 1000 rows on ACME, which has exactly 1000 rules
  (838 enabled + 162 disabled; severities sum to 1000). QA1 `page_size=3000` returned all 963. **measured**. Whether a
  page larger than 1000 returns more than 1000 rows is **not proven**: no tenant tested has more than 1000 rules.
- Response: `{"total_count", "page_number", "page_size", "items": [...]}`. No page count, no has-next, no link.
  **documented** and **measured**. `/v2/rules/` returns `{"rules": [...], "metadata": {...}}` instead.
- Past the end: `page_size=500&page_number=3` and `page_size=1000&page_number=2` return 200 with 0 items. **measured**
- Silent rules are excluded by default (`execution_mode`); ACME has none (`execution_mode=silent` total 0). **measured**
- Sort stability:
  - `sort_by=name` is **not safe** for paging. ACME has 21 duplicated rule names. At `page_size=3` rule `DIzSDGyZIy`
    is on page 1 and page 2 (three repeats, same result), because two rules share the name
    "Abstract Amplify ATT&CK Chain - AI-Assisted Cloud Account Takeover (AWS)" and the sort has no tie-breaker. The
    other rule of that name is missed. **measured**
  - Full walks: `name ASC` 100 and 7, `created_at ASC` 100 and 7, `updated_at DESC` 100 all 1000 distinct;
    `updated_at DESC` at 7 returned 999 distinct (one repeat, one missed; there is one tied `updated_at` on ACME).
    **measured**
  - `sort_by=created_at&sort_order=ASC` is the safest order for paging: new rules land at the end and creation times
    do not change. **inferred**. It has no tie-breaker either, but there are no ties today: 0 duplicate `created_at`
    among ACME's 1000 rules and QA1's 963. **measured**

### `/v1/dashboard/metrics` and `/v3/pipelines/metrics/`

Not paged. `/v1/dashboard/metrics` takes `timeframe` (1D, 1W, 1M, 3M, 1Y) only. **documented**

### The docs site is wrong on pagination

The captured getting-started page says "Use page and size query parameters: `GET /v1/rules?page=2&size=20`"
(**documented**, `docs/platform-docs/api-reference__guides__getting-started.md`, captured 2026-09-13 from QA1 docs).
The spec and live API use `page_number`/`page_size`, and `/v1/rules/` is deprecated and returns 500 per the spec.
`docs/DOC-SPEC-RECONCILIATION.md` already records this mismatch. The live page was not re-read today (no browser).

## 2. Which CCF paging mode fits

Microsoft's paging types (**documented**, Learn page above, "Paging configuration"):

| Type | Needs from the API | Abstract has it? |
|---|---|---|
| `LinkHeader` / `PersistentLinkHeader` / `NextPageUrl` | a next link in a header or the body | No |
| `NextPageToken` / `PersistentToken` | a token or cursor in the response | No |
| `Offset` | an offset query parameter (CCF sends "all events ingested + 1") | No offset parameter on these endpoints |
| `CountBasedPaging` | a page-number parameter | **Yes: `page_number`** |

`CountBasedPaging` is the only fit. Its fields (**documented**): `pageNumberParaName` (required), `PageSize`,
`ZeroBasedIndexing` ("Flag that indicates that the count is zero based"; default not stated), `HasNextFlagJsonPath`,
`TotalResultsJsonPath`, and `PageNumberJsonPath` and `PageCountJsonPath`, both "Required if `totalResultsJsonPath` is
provided". `pageSizeParameterName` is not listed for this type, but published connectors use it with
`CountBasedPaging` (Cyble Vision, Vaikora).

Why the earlier attempts failed:

- **"Missing PageCountPath"**: setting `totalResultsJsonPath` makes `pageCountJsonPath` mandatory, and the API has no
  page count. That is Microsoft's documented rule, not a CCF bug. **documented** + **measured** (evidence 363). Do not
  set `totalResultsJsonPath`.
- **First page twice**: the probe (`lab/r5/prove_api_connector.py` line 80) set `pageNumberParaName`, `pageSize`,
  `pageSizeParameterName` and **no `zeroBasedIndexing`**. CCF sent no page number, then 1, then 2 (evidence 363 and the
  November mock). The API is 1-based and serves page 1 for no page number, so page 1 came twice. That sequence is what
  zero-based counting produces when the first page's number is left out (0 is implicit, then 1, 2). So the duplicate is
  explained by 0- vs 1-based numbering: CCF behaved zero-based by default, and the API is 1-based. **inferred**
  (the default value of `ZeroBasedIndexing` is not documented).
- Published connectors for 1-based APIs set `"zeroBasedIndexing": false` explicitly, and Delinea also puts the first
  page number in `queryParameters` (`"Page": "1"`). **documented**:
  - Delinea: <https://github.com/Azure/Azure-Sentinel/blob/master/Solutions/Delinea%20Platform/Data%20Connectors/DelineaAuditLogs_ccf/Delinea_PollingConfig.json>
    `{"pagingType": "CountBasedPaging", "pageNumberParaName": "Page", "pageSize": 200, "zeroBasedIndexing": false}`
    with `queryParameters` `{"PageSize": "200", "Page": "1", ...}`
  - Cyolo: <https://github.com/Azure/Azure-Sentinel/blob/master/Solutions/Cyolo/Data%20Connectors/CyoloAuditLogs_ccf/CyoloAuditLogs_PollingConfig.json>
    `{"pagingType": "CountBasedPaging", "pageNumberParaName": "_page", "pageSize": 1000, "zeroBasedIndexing": false}`
  - Zero-based examples for contrast: VMware Workspace ONE and meshStack set `"zeroBasedIndexing": true`.

### Recommended paging block (to prove in the lab before shipping)

Rules poller:

```json
"request": {
  "queryParameters": {"page_number": "1", "page_size": "500", "sort_by": "created_at", "sort_order": "ASC"}
},
"paging": {
  "pagingType": "CountBasedPaging",
  "pageNumberParaName": "page_number",
  "pageSize": 500,
  "pageSizeParameterName": "page_size",
  "zeroBasedIndexing": false
}
```

**Paging is recommended for the rules poller only**, where the whole list on every poll is the intent.
`/v1/insights/` has no time filter, so `CountBasedPaging` would walk the whole insight history every poll and stop only
at the end: on QA1 that is 54,305 rows and about 109 calls every 15 minutes (about 5.2 million billed rows a day).
**inferred** from the measured total. For insights, keep **no paging** and raise `page_size` to 1000 (the API maximum).
The only way to bound an insights walk is a day-granular `created_date={_QueryWindowStartTime}` with
`queryTimeFormat: yyyy-MM-dd`, which loses status changes on older insights (the round-4 design in `aco-release`).

Duplicate parameter check: the block names `page_number` both in `queryParameters` and as `pageNumberParaName`. If CCF
appends instead of replacing, the API gets `page_number=1&page_number=2`. Live, the **last value wins** on both
`/v3/rules/` and `/v1/insights/` (`...&page_number=1&page_number=2` returned page 2's ids and `page_number: 2`).
**measured**. So the block is safe either way.

- No `totalResultsJsonPath`, no `hasNextFlagJsonPath` (the API has neither page count nor has-next). CCF then stops on a
  short or empty page; the API returns 0 items past the end (measured). That CCF stops this way is **inferred** from
  the November mock and evidence 363 (it stopped after page 2 of 1000 rules at 500).
- Pass test (rules): one poll stores exactly `total_count` rows with `total_count` distinct ids (1000 on ACME). If the
  first page still repeats, try `"zeroBasedIndexing": true` next; if that sends `page_number=0` the API answers 422,
  which shows in the connector's health table. One change per test.
- Until that passes, the one-call design is the safe fallback, and it can carry more than today: insights
  `page_size=1000` (the API maximum; covers all 451 ACME insights), rules `page_size=1000` or larger (accepted; above
  1000 unproven). **measured**

## 3. Per-rule hit or finding counts in one call

- `/v3/rules/` has no count field. The spec's `V3RuleDetail` has none, and a live item with
  `finding_count_window=7d&sort_by=finding_count&sort_order=DESC` has no key containing "count" or "find". The window
  and the sort are accepted; the count is not returned. **documented** + **measured**
- `GET /v2/rules/metrics` returns finding counts over time per rule (`total_actions`, `timeseries`), but `rule_id` is
  required (`minItems: 1`; no id returns 422 `too_short`). One poller with fixed query parameters cannot supply the
  current rule ids. **documented** + **measured**
- `GET /v3/rules/mitre` returns, in one call, per-technique `finding_count` with rule totals
  (`{"summary": {"total": 892, "enabled": 750}, "tactics": [{"techniques": [{"id", "total", "enabled", "finding_count"}]}]}`
  on ACME). That is per technique, not per rule. **measured** (also in memory, Caesars readiness notes).
- So per-rule counts in one call: **not available**. The connector's approach (count insights per
  `created_by_entity_id` where `created_by_entity_type == 'rule'` in Sentinel) stands. Note that a rule's findings
  are not the same as its insights (several findings can group into one insight). **inferred**

## 4. Pipeline volume in and out, and "Data Reduction"

- `GET /v3/pipelines/metrics/` with no `pipeline_id` returns `{}` (also with `category=SOURCE`, `ROUTE`,
  `DESTINATION`); `/v2/pipelines/metrics/` likewise. **measured**. The spec says "omit for all pipelines on the
  instance", which is **wrong** live. Per-pipeline in/out needs the ids, so not one fixed call. A list of ids does work:
  all 100 ACME pipelines in chunks of 20 to 25 ids returned metrics for all 100. **measured**
- `GET /v1/dashboard/metrics?timeframe=1D` returns three hourly series (`data_volume`, `data_reduction`,
  `total_findings`), each with `value[]` (24 points, `{"id", "type", "key", "data"}`), `rate` and `total`. Values are
  fractional, also for findings (2071.26 in one hour), so the series are averaged or resampled, not raw counts.
  **measured**
- ACME today (1D): `data_volume` total 6.71 GB, `data_reduction` total 7.77 GB. **measured**
- Meaning, from memory (verified on Sequoia, `feedback-verify-tenant-before-report`): `data_volume` is bytes retained,
  `data_reduction` is bytes removed, raw ingest = volume + reduction. Yum notes say the dashboard's aggregate reduction
  "double-counts fan-out across XSIAM + RTSA + Cold Storage". **documented (memory)**
- **ACME contradicts the Sequoia rule "raw ingest = volume + reduction"**: it gives 14.5 GB for the day, while the
  source pipelines took in 6.37 GB over 24 hours (`/v3/pipelines/metrics/`, all 30 sources). **measured**. Do not
  reuse that rule. The Yum note about fan-out supports the reading below.
- ACME cross-check against per-pipeline metrics for the same hours (**measured**):

  | Hour (UTC) | Dashboard volume | Dashboard reduction | Source out | Route in | Route out | Route in - out |
  |---|---|---|---|---|---|---|
  | 2026-12-04 11:00 | 2.98e8 | 3.38e8 | 2.83e8 | 6.38e8 | 2.52e8 | 3.86e8 |
  | 2026-12-04 20:00 | 2.91e8 | 3.26e8 | 2.51e8 | 5.66e8 | 2.42e8 | 3.23e8 |
  | 2026-12-05 05:00 | 2.59e8 | 2.93e8 | 3.10e8 | 6.85e8 | 3.15e8 | 3.70e8 |

  Route pipelines take in about 2.3 to 2.5 times what sources put out: each source feeds several routes (ACME has
  30 sources, 66 routes, 4 destinations). `data_volume` tracks source output; `data_reduction` tracks the sum over
  routes of bytes in minus bytes out. So reduction counts every routed copy, and it can exceed volume whenever events
  fan out to routes that drop them. **inferred** (the figures track each other but do not match exactly; bucket
  alignment and the averaging are unknown).
- Consequence for the workbook: do not compute a reduction rate as reduction / volume, nor as reduction /
  (volume + reduction), without saying it counts fan-out. Ask Abstract engineering for the definition before
  publishing a rate. **inferred**

## 5. Linear tickets

No ticket found on page counts, next links or a time filter for `/v1/insights/`, `/v3/rules/` or the metrics
endpoints. Related tickets (status as of 2026-12-05):

| Ticket | Title | Status | Relevance |
|---|---|---|---|
| AE-7506 | Pagination takes priority over sorting in Insights page | Canceled (2026-12-03) | UI sorted only within a page (QA1, 2025-06). Not the API behaviour measured today. |
| AE-6812 | Sorting applies only on current page in Insights | Canceled (2026-12-03) | Same family. |
| AE-7500, AE-7502, AE-7504 | Insights sort by severity, title, assignee wrong | Backlog | Insights sort defects in the UI. |
| AE-19493 | [API] Insights time charts drop the last bucket and count a partial first bucket in full | Testing | Insights time bucketing in the v2 widget engine; not `/v1/dashboard/metrics`. |
| AE-16218 | [OMF] Pipelines Overview Page not showing reduction and enrichment as expected | Backlog | Reduction computed across different stages (source raw in vs destination out). Same class of question as "Data Reduction" above. |
| AE-16139 | [CRA, BMC] Pipelines Table UI not Showing Reduction for Functions on Sources | In Progress | Reduction reporting. |
| AE-17407 | Connector results cannot be paged: the response carries no pagination block | Blocked | Federated search, not these endpoints. |
| AE-18427 | Federated search: every next page repeats the last row of the previous page | Released | Federated search. |
| AE-14677 | Audit Logs: page size 250 and 500 return 422 | Todo | Page-size caps differ per endpoint. |
| AE-16191 | Add pagination to functions api | Testing | `GET /v1/functions` ignores paging today (memory). |

Nothing was filed or edited. Candidate findings to raise (draft only, not filed): null `updated_at` sorting first with
no tie-breaker on `/v1/insights/`; `sort_by=name` without a tie-breaker on `/v3/rules/`; `/v3/pipelines/metrics/`
returning `{}` when the spec says no id means all pipelines; no page count or has-next on list endpoints.

## Open items

1. Lab-prove the paging block above (rows = `total_count`, distinct = `total_count`) on ACME rules and QA1 insights.
2. Decide the insights sort: `-created_at` pages stably but misses status changes; `-updated_at` sees status changes
   but puts never-updated insights first and pages them unstably.
3. Get the definition of `data_reduction` from Abstract engineering.
4. Re-read the live docs page when an Abstract-signed-in browser is available, and search Notion when the connector is
   authorised.
