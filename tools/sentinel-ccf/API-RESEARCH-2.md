# API research, part 2: live docs, Notion and Linear

Read on 2026-12-05 in a browser signed in to the Abstract app, the docs site, Notion and Linear. Nothing was written to
any of them. This follows `API-RESEARCH.md`. The labels: **documented** means a source says it, quoted with a link;
**not found** means a search turned up nothing; **measured** and **inferred** mean the same as in part 1. Customer
names are left out, including the customer tags at the start of some ticket titles.

How the docs were read: `docs.abstractsecurity.app` answers 307 to the app login until the app's **Docs** button has
been clicked, which sets the session cookie. After that, all 397 non-endpoint pages in the docs sitemap were fetched
and searched, plus the endpoint pages named below. Notion was searched with its own search box (the same query the UI
runs). Linear was searched with the Linear connector.

## 1. API pagination, as documented

### The getting-started guide is still wrong

**documented**. <https://docs.abstractsecurity.app/docs/api-reference/guides/getting-started/#pagination>:

> "List endpoints return paginated results. Use page and size query parameters: `GET /v1/rules?page=2&size=20`"

That is the only pagination text in the guide. It does not mention page numbering, limits or response fields. The
example is the same as in the QA1 copy captured on 2026-09-13.

The guides do not agree with the endpoint pages on the same site. Each endpoint page below was rendered and its query
parameters read:

| Guide example | What the endpoint page documents | Guide right? |
|---|---|---|
| Getting started: `GET /v1/rules?page=2&size=20` | [`GET /v1/rules/`](https://docs.abstractsecurity.app/docs/api-reference/get-rule-list-v-1-rules-get/) (deprecated): `page_number` "1-based", default 1; `page_size` default 10 | **No**. Wrong parameter names, and the endpoint is deprecated in favour of `/v3/rules/`. |
| Rules History guide: `?rule_id=<id>&page=1&size=50` | [`GET /v2/rule-history/`](https://docs.abstractsecurity.app/docs/api-reference/list-rule-history-v-2-rule-history-get/): `page_number` "1-based", default 1; `page_size` "> 0 and <= 100", default 50 | **No**. Wrong parameter names. |
| Models guide: `/v1/models/<model-id>/records?page=1&size=50` | [`GET /v1/models/:model_id/records`](https://docs.abstractsecurity.app/docs/api-reference/get-records-v-1-models-model-id-records-get/): `pageSize` (required) and `page` (required), "0-based number of pages to skip"; also `sortColumn`, `sortOrder` | **Partly**. `page` is the right name, but `size` should be `pageSize`. Because `page` is 0-based, `page=1` is the second page. |

So the docs show **three** paging conventions, not one. Most list endpoints use `page_number`/`page_size` and are
1-based. Model records use `page`/`pageSize` and are 0-based. Event search uses `limit` and a cursor (see below). We
measured only the first convention, on insights and rules.

### Endpoint pages match our measurements

**documented**. `GET /v3/rules/`
(<https://docs.abstractsecurity.app/docs/api-reference/v-3-get-rule-list-v-3-rules-get/>):

- `page_number`: "Possible values: > 0. 1-based page to return. Default value: 1".
- `page_size`: "Possible values: > 0. Items per page. Default value: 20". **The docs give no maximum.** This matches
  part 1, where a request above 1000 was accepted.
- `sort_by`: name, severity, is_enabled, created_at, updated_at, created_by, updated_by or finding_count. The default
  is `updated_at`, and `sort_order` defaults to `DESC`. No tie-breaker is mentioned.
- Response: `total_count` ("Total items matching the query across all pages"), `page_number` ("1-based index of the
  page returned"), `page_size` ("Maximum items this page can hold") and `items`. **There is no page count or has-next
  field.** This matches what we measured.

**not found**: the docs API reference has no page for `GET /v1/insights/`. The sitemap has 165 endpoint pages (562
paths minus 397 guide and other pages), and none of them is an insights list. The page-size limit of 1000 and the `PaginationInfo` metadata are documented only in
the merged spec.

**not found**: nothing in the docs says whether sorting is stable, for any endpoint.

Event search pages differently from the list endpoints. **documented** in the Event Analysis guide
(<https://docs.abstractsecurity.app/docs/api-reference/guides/event-analysis/>): `/v1/dataview/search` takes `limit`
("1 to 10,000. Defaults to 30"), `page_number` ("Offset pagination") and `search_after` / `search_before` ("Cursor
pagination. Pass the last_sort or first_sort from the previous response"). That cursor exists only for event search.
The insights and rules lists do not have one.

### Conflicts with our measurements

- **`/v3/pipelines/metrics/` without a pipeline id.** The docs page
  (<https://docs.abstractsecurity.app/docs/api-reference/get-raw-io-metrics-v-3-pipelines-metrics-get/>) says:
  "`pipeline_id`: Pipelines to report on. Repeat the parameter for more than one; omit for all pipelines on the
  instance." We measured `{}` when it is omitted, so the live docs are wrong in the same way as the spec. The page
  also lists `category` and `keys` (`total_bytes_in`, `total_bytes_out`, `total_eps_in`, `total_eps_out`,
  `total_fate_bytes_in`, `total_fate_bytes_out`), and it recommends the POST variant for long id lists.
- **The `page`/`size` examples** in the Getting started and Rules History guides contradict their own endpoint pages
  and our measurements. The Models guide example contradicts its endpoint page (`size` should be `pageSize`), but the
  endpoint's `page` parameter is real. We have not measured model records.

## 2. The dashboard "Data Reduction" metric

### What is documented

**documented**. `GET /v1/dashboard/metrics`
(<https://docs.abstractsecurity.app/docs/api-reference/get-dashboard-metrics-v-1-dashboard-metrics-get/>):

> "Returns the aggregate pipeline metrics shown on the dashboard for the selected timeframe: volume ingested, volume
> forwarded and the reduction between them, each with its comparison against the preceding window of the same
> length."

The response schema is shown only as `dashboard_metrics: object`, with no fields defined. The v2 endpoint is marked
deprecated: "Temporary endpoint backing an in-progress dashboard revision … Use GET /v1/dashboard/metrics instead."

**not found**: no docs page, Notion page or Linear ticket defines the dashboard's `data_volume` or `data_reduction`,
or says how they are computed. The Dashboard docs page (<https://docs.abstractsecurity.app/docs/dashboard/>) covers
Platform Throughput, System Metrics and Destination Metrics. It does not mention a reduction figure.

**measured**: today the ACME Demo dashboard shows no "Data Reduction" tile. It shows "Event Volume, Daily total: 2GB /
7.1GB, Raw in 2GB/day, Out 7.1GB/day", so the out figure is larger than the in figure.

### Related pages (the Pipelines page, not the dashboard)

**documented**. Docs page "Data Reduction Overview"
(<https://docs.abstractsecurity.app/docs/pipeline/data-reduction-overview/>). A Notion copy has the same title:
<https://app.notion.com/p/abstractsecurity/Data-Reduction-Overview-33bd880fe2a280eab030c34c1516fa92>. It covers the
**Pipelines** page, not the dashboard. It compares "Raw, pre-parsed volume" with "Storage Volume" and excludes Real
Time Storage and AbstractLake from both:

> "Data routed to Abstract's default destinations like Real Time Storage and Analytics or AbstractLake are not
> considered when calculating this input volume."

It also says that enrichment is expected: "in some cases, you may observe an enrichment meaning the outbound data
volume is larger than the inbound raw volume". For each destination: "This comparison is performed independently for
each route, which is why the enrichment or reduction values may differ across destinations."

**documented**. Linear:

- AE-16218, "Pipelines Overview Page not showing reduction and enrichment as expected", Backlog
  (<https://linear.app/abstract-security/issue/AE-16218>). In the By Destination table the row divides "two different
  stages: ingress is each source pipeline's raw, pre-parse bytes; egress is the destination pipeline's output after
  parsing grew the events". So parsing shows up as +147.5% and +175% enrichment, which hides a drop.
- AE-16139, "Pipelines Table UI not Showing Reduction for Functions on Sources", In Progress
  (<https://linear.app/abstract-security/issue/AE-16139>). The table shows a reduction when the functions are on the
  route, but not when they are on the source.
- AE-18649, "Pipelines overview: replace the data reduction hero with a data routing overview", Testing
  (<https://linear.app/abstract-security/issue/AE-18649>). The old hero "double counts a source that has two routes to
  the same destination", and "its headline number is hard to explain". Also: "On real tenants, 'All destinations'
  usually reads as enrichment, because Real Time Search and Abstract Lake both enrich about 30%." The new "Filtered"
  figure "is the sum of max(0, in − out) across destinations".

### Why reduction can be larger than volume

Reduction being larger than volume is **not a contradiction in itself**. It would be one only if `data_volume` meant
ingest, and no source says what `data_volume` means. Part 1 read it as bytes retained and read `data_reduction` as
bytes removed. Under that reading, a reduction larger than the volume just means more than half the bytes were
removed.

The real anomaly in part 1 is a different one. On ACME, volume plus reduction came to 14.5 GB for the day, while the
source pipelines took in 6.37 GB. The total is more than twice what came in.

**inferred**, not documented: fan-out explains that total. AE-18649 says the old reduction hero "double counts a
source that has two routes to the same destination". In part 1, the hourly `data_reduction` followed route in minus
route out, summed over routes, and did not follow source ingest. Every route counts the same source bytes again, so
summed over routes, the bytes removed and the bytes kept can add up to more than the bytes that came in. This is the
answer to the caller's question: the sum can be larger than ingest, and reduction can be larger than volume, because
both are counted per route.

AE-16218 and AE-16139 concern the Pipelines table, not the dashboard. What they show is that reduction figures depend
on where a function sits (source, route or destination) and on whether bytes are counted before or after parsing.
**No source gives the dashboard formula**, so do not put one in customer copy.

## 3. Federated search

### What it is

**documented**. Notion "Federated Search — PRD"
(<https://app.notion.com/p/abstractsecurity/Federated-Search-PRD-313d880fe2a280b08921da9d4a3150c4>):

> "We want to let analysts search data wherever it already lives, without forcing them to ingest it first. One query
> language, one search bar, results from multiple places."

The PRD describes two kinds of source. Indexed sources are customer S3 data indexed into QuickWit. Live-query sources,
such as Splunk, Athena and BigQuery, are queried in place: the query is translated to the source's own language and
runs at query time.

### How a search runs

**documented**. Notion "Federated Search as Connectors"
(<https://app.notion.com/p/abstractsecurity/Federated-Search-as-Connectors-3c3d880fe2a281c8a179f1da6db06302>):

> "Right now each source has its own adapter … The dispatcher fans a query out to every selected adapter, each adapter
> runs and paginates on its own, and the results are pushed as SSE frames through Redis … Pagination is per-source.
> Every source keeps its own cursor and we stitch them together."

The page proposes moving the connectors onto the integration base. A worker would write rows into a QuickWit results
index, and the stream would read them back with `search_after`. A comment in the PRD says that sorting and dedup
happen per source and "results across sources are never merged". AE-19106 ("show results from every selected source
in one grid", Testing) is changing that.

**documented**. The docs changelog
(<https://docs.abstractsecurity.app/docs/changelog/integration-updates/>) records federated-search connectors for
Splunk (2026.10.22), OpenSearch/Elasticsearch and Amazon Athena (2026.11.05), and Azure Log Analytics with Microsoft
Sentinel workspaces and CrowdStrike NG-SIEM (2026.11.19). The Azure entry:

> "Runs queries against workspace tables at search time, including data older than Abstract's ingestion window, and
> returns results in the Abstract Common Schema without ingesting data."

**not found**: a docs page on how to use federated search. The Views pages do not mention it. The only other mention
in the docs is "Federated Storage", in "Introducing Abstract Security".

### Is it GA? No

**documented**. The Notion release page "Federated search improvements"
(<https://app.notion.com/p/abstractsecurity/Federated-search-improvements-417d880fe2a281ed985fccef0321900f>):

- Release status: **"POV first"**.
- On 14 November, `enable-federated-search` was on for one POV customer, two Abstract tenants and internal
  instances. Views federated search was on only for that customer and internal. In the page's own words: "So it's POV
  first. … Federated Search licensing still being worked out."

**documented**. AE-18944, "[License] Gate Federated Search on the FEDERATED_SEARCH add-on", Backlog
(<https://linear.app/abstract-security/issue/AE-18944>): "Federated Search is sold as an add-on on top of any base
license, but web-api gates it only with the per-instance feature flag `enable_federated_search`."

### Open paging and correctness tickets (all **documented**)

- AE-17407 (Blocked): connector results carry no pagination block, so only the first page can be reached.
- AE-18427 (Released 2026-11-05): every page after the first repeated the last row of the previous page.
- AE-18382 (Reopened): when the total is an exact multiple of the page size, a next page is offered after the last
  one, and it comes back empty.
- DATA-463 (Testing: QA): "Keyset tie handling drops/duplicates rows at page boundaries on Splunk, ClickHouse,
  Datadog, CrowdStrike".
- AE-16265 (Testing): only the page size is retrieved, not the real search count.
- AE-19514 (Backlog): the page is not shown in FGS Views.
- The Notion page "Federated Search - Stabilization" (stage Completed, tentative release 2026-11-05) lists "Paging and
  result correctness" as a workstream.

## 4. Abstract MCP server, Copilot Studio and Security Copilot

### The MCP server is documented and live

**documented**. Docs "Abstract MCP Server"
(<https://docs.abstractsecurity.app/docs/getting-started/abstract-mcp-server/>), which also has a Notion copy
(<https://app.notion.com/p/abstractsecurity/Abstract-MCP-Server-3b3d880fe2a28088a1ffd5039d4a126a>):

- Endpoint: `https://mcp.abstractsecurity.app/mcp`.
- Sign-in is either OAuth in the browser ("Access tokens are valid for 24 hours") or an API key sent as
  `Authorization: Bearer` for unattended agents. "An API key acts as the user who created it."
- The Notion page "MCP Server Launch" says the server was "shipped to prod (not a prototype)".

### Microsoft Copilot Studio is documented

**documented**. The same docs page has a "Microsoft Copilot Studio" section:

> "You can connect the Abstract MCP Server to a Microsoft Copilot Studio agent by adding it as an MCP tool."

The setup: in the agent, go to Build, then Tools, then Add, then Model Context Protocol. Set Authentication to "OAuth
2.0" and Configuration type to "Dynamic (with discovery)". The description must be at least 10 words. The tools it
lists include "Search events, Get timeline, List views, Get view, Create view, and Update view".

**documented**. SUP-427, "Abstract MCP integration with Copilot", Done 2026-10-22
(<https://linear.app/abstract-security/issue/SUP-427>). A customer built a Copilot Studio threat-hunt agent on the MCP
server. Support tested the same OAuth and dynamic-discovery setup, and the customer confirmed: "I was able to connect
to the MCP server". Support's first reply was: "We haven't had many try to implement with co-piliot agent yet."

### Microsoft Security Copilot

**not found**: no plugin, plan or docs page. Searches for "Security Copilot" in the docs, Notion and Linear found only
unrelated Graph API tickets about collecting Microsoft 365 Copilot interaction logs (INT-2153, INT-2615, INT-2651).

Related, **documented**: DATA-327, "MCP server: expose federated search as discoverable, invocable capabilities",
Backlog. DATA-575, "FS MCP tool: get_search_results", Backlog.

## 5. Co-managed monitoring service

**not found**: no single internal page that says Abstract monitors a customer's health, parsing, failed or expired
integrations, problem rules and unworked insights as a service. The closest sources are below, and two of them
disagree.

**documented**. Approved questionnaire answers in Notion:

- "MDR and Co-Managed Capabilities", last updated 2026-04-20
  (<https://app.notion.com/p/abstractsecurity/MDR-and-Co-Managed-Capabilities-348d880fe2a2818db569de82e94895e6>):
  > "Abstract is a security data pipeline and analytics platform and is not itself an MDR provider. Abstract is
  > commonly used in co-managed models to complement an existing MDR/MSSP by normalizing and enriching telemetry
  > upstream, running detections/insights, and forwarding high-fidelity outputs to the customer's MDR/SIEM workflow
  > for triage and response."
- "Do you offer managed or co-managed services? What support levels and response times are included?", last updated
  2026-04-29
  (<https://app.notion.com/p/abstractsecurity/Do-you-offer-managed-or-co-managed-services-What-support-levels-and-response-times-are-included-352d880fe2a281ff8984f3d891cd9f1a>):
  > "We support co-managed operating models and offer tiered support levels, including premier support with 24/7
  > monitoring and severity-based response times."

**documented**. The Notion page "Service Catalog: Standard vs Premier vs PS", owned by Customer Success leadership and
marked "pricing pending final approval"
(<https://app.notion.com/p/abstractsecurity/Service-Catalog-Standard-vs-Premier-vs-PS-405d880fe2a281479231c042cc234df2>):

- Every customer gets "Break-fix; existing integrations kept running". The request table puts "Source stopped sending
  / pipeline broke" and "Parser broke after a vendor log change" under Standard.
- "Tune detections, reduce noise" is under Premier.
- Premier "isn't: faster support response (MSA §5 applies to everyone), migrations or multi-week builds, or a managed
  SOC service."
- **This conflicts with the questionnaire answer above**, which links Premier to "24/7 monitoring and severity-based
  response times". Ask Customer Success which is current before quoting either one.
- The "Abstract Premier Delivery Guide" has the same scope and adds "Not a managed SOC".

**documented**. Product features that do this monitoring, run by the customer:

- The Notion page "Integration Health Monitoring"
  (<https://app.notion.com/p/abstractsecurity/Integration-Health-Monitoring-330d880fe2a280da9d77d3f4277ac4dd>)
  describes three alerts, Event Source Silent, Event Volume Below Normal and Event Volume Above Normal, at integration
  and device level. "When a condition is met, the platform automatically creates an Insight — categorized as
  collection."
- The Notion page "Rule Health Monitoring and Stale Rule Visibility" is a delivered item. It addresses "no scalable
  way to identify detection rules that have stopped triggering".
- The Notion page "Agent: Integration health monitoring (guidance and recommendations)" is marked Completed. Its goal
  is "Never fail silently". This is a product goal, not a service commitment.

**not found**: anything that treats unworked or aged insights, or expired integration credentials, as something
Abstract monitors as a service. Expired credentials show up only as individual customer tasks.

## 6. "Any source, built for you"

**not found**: the phrase itself, and any published turnaround or SLA for custom integrations.

**documented**. Abstract builds integrations on request:

- The Notion page "Integration Request Process"
  (<https://app.notion.com/p/abstractsecurity/Integration-Request-Process-3d7d880fe2a280e7a93fe09ad5174235>) says each
  request becomes a Linear "New Integration Request" ticket, one per type (Event Source, Event Destination,
  Enrichment, Action). On timing: "Where possible, customer requests should provide approximately 3 weeks' lead time
  to allow the Integration team to plan more efficiently. Urgent requests may require a shorter timeline." This is
  internal guidance, not a promise to customers.
- The Service Catalog (linked above) puts "Build a net-new custom integration" under a **PS SOW**, and "Onboard a new
  log source after Day 30" under Premier. **A "built for you" claim that implies no cost would conflict with the
  catalog.**

**documented**. Customers can build their own:

- Docs "Upload an Integration"
  (<https://docs.abstractsecurity.app/docs/integrations/manage-your-integrations/upload-an-integration/>): "You can
  upload any custom integration into Abstract to connect an external system or data source that is not listed on the
  platform." The steps are to download the Integration Builder, build and validate with its Makefile and Docker, then
  upload until it shows "Validation Passed".
- Docs "How to build a parser/mapper"
  (<https://docs.abstractsecurity.app/docs/integrations/how-to-build-a-parser-mapper/>).
- Docs "Upgrade Integration" offers the option "Keep custom parser … The new version's default parser will not replace
  it."
- The Models API guide (<https://docs.abstractsecurity.app/docs/api-reference/guides/models/>): "You can also build
  custom Models for anything that benefits from being a queryable, joinable table, such as your asset inventory, a
  service catalog, or a list of approved third-party vendors."

## 7. Linear tickets on API paging and sort stability

**not found**: no ticket about the insights or rules **list APIs** missing a page count or has-next flag. None about
their unstable sorts either: insights by `-updated_at` with null rows, or rules by name with duplicate names. Searches
tried: pagination, page_number, has_next, total_pages, tie-breaker sort, updated_at null sort, insights duplicate
across pages, pipelines metrics pipeline_id.

**documented**. API-level tickets we did not already know:

- AE-19169, "/v1/alerts/devices returns partial device lists for the same query", Todo
  (<https://linear.app/abstract-security/issue/AE-19169>). Paging with `page_size=100&page_number=1..3` against a
  `total_count` of 288 gave "Item totals 288, 200, 288, 0, 200". This is the clearest API ticket showing that a page
  walk cannot rely on `total_count` to know it is finished.
- DATA-463, "[Federated Search] Keyset tie handling drops/duplicates rows at page boundaries …", Testing: QA. This is
  the same tie-breaker problem, in the federated gateway.
- AE-14181, "Unable to query data when more than 10000 at same timestamp.", Canceled. Event search, with ties on the
  sort key.
- AE-8717, "Rules sort by name not working correctly", Canceled: "the url params seem to be passed to the server but
  are not working properly". AE-8087, "Unexpected behavior with sorting rules", Canceled: sorted by name, upper-case
  and lower-case names are not in a consistent order (QA1, page 83). Both were filed from the UI but describe how the
  server orders results, and both were closed without a fix.
- DATA-518, "[Views] Column-header sort only sorts the current page — push it to the backend", Backlog. This one is a
  UI issue.
- AE-16191 ("Add pagination to functions api", Testing) and AE-14677 (audit-log page sizes 250 and 500 return 422)
  were already known.

## Summary of conflicts with our measurements

1. `/v3/pipelines/metrics/`: the live docs say that omitting `pipeline_id` returns "all pipelines on the instance". We
   measured `{}`.
2. The Getting started and Rules History guides document `page`/`size`. Their own endpoint pages and the list APIs we
   measured use `page_number`/`page_size`. The Models guide is half right: model records really do take `page`, which
   is 0-based, but the size parameter is `pageSize`, not `size`.
3. The `/v1/dashboard/metrics` docs describe three things: "volume ingested, volume forwarded and the reduction
   between them". We measured two volume-like series and a findings series: `data_volume`, `data_reduction` and
   `total_findings`. No source says whether `data_volume` is ingested or forwarded bytes. The anomaly we measured is
   volume plus reduction (14.5 GB) coming to more than twice source ingest (6.37 GB). Reduction being larger than
   volume is not an anomaly by itself.
4. Nothing we found contradicts 1-based paging, the missing page count and has-next flag, or the unstable sorts. The
   docs say nothing about sort stability. `/v3/rules/` documents no maximum `page_size`, which matches what we
   measured.
