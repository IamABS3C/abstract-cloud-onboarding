# abstract-sentinel 1.2.2

Each part below was run on 2026-12-10 with `cli/lab/r12_served.sh`: the publish_destinations build served on 127.0.0.1,
install.sh downloaded to a file and run, into a temporary HOME with HOME, ABSTRACT_SENTINEL_HOME and PSModulePath inside
it. Azure is the lab subscription. The Azure CLI's sign-in cache stays in the real `~/.azure` (AZURE_CONFIG_DIR points at
it); nothing else was read from or written to the real home folder by these runs.

## 1. The report's price, reduction and keep options

**The cause.** compare.py and suite_gate.py each loaded the catalog. compare.py put the options into its own copy's
defaults; `suite_gate.fill`, which fills every query, read the other copy. So `--price-per-gb`, `--reduction-pct` and
`--keep-pct` changed the JSON's `parameters` block and nothing else. Now `fill` takes the values to use, and compare.py
passes the catalog's defaults with the run's options over them. The catalog is no longer changed in place.

**The test.** `test_each_report_option_reaches_the_queries_that_use_it` fills every catalog entry with and without each
option and asserts which queries change. On 1.2.1 it failed with no query changed (`('PricePerGB', [])`). Now:

- the price changes the seven entries that use it: c-vol-kpi, c-vol-tables, c-dup-within, c-tier, c-routing,
  c-scenarios and c-compare;
- the reduction and the keep values change c-scenarios only.

`test_report_options_must_be_numbers` refuses a value that is not a plain number in range, because the value is written
into KQL.

**The installer.** The installer had no such options: `Invoke-AbsCompare` passed only the workspace, the days and the
output folder, and `--price-per-gb` was an unknown option. 1.2.2 adds `--price-per-gb`, `--reduction-pct` and
`--keep-pct` to `discovery compare` and `discovery assessment`. They are kept in the settings (`discovery.pricePerGb`,
`reductionPct`, `keepPct`), so a menu run with that settings file passes them too. The Pester tests are in
`cli/tests/Release122.Tests.ps1` and failed on 1.2.1.

**Live, from the served 1.2.2.** `discovery compare` ran read-only on the lab workspace (abstract-sentinel-solution-lab),
30 days, at USD 100 and then USD 200 a GB, back to back. This is measured.

| Scenario | GB a day, Analytics | USD a month at 100 | USD a month at 200 | Ratio |
|---|---|---|---|---|
| Today | 0.03 | 103 | 207 | 2.01 |
| 1. Reduce and shape before ingest | 0.02 | 72 | 145 | 2.01 |
| 2. Abstract as first tier | 0.01 | 23 | 47 | 2.04 |
| 3. Keep Sentinel, re-tier | 0 (Auxiliary 0.03) | 0 | 0 | n/a |
| 4. Phased | 0.02 | 72 | 145 | 2.01 |

- **Ratios.** Doubling the price doubles every Analytics cost. The ratios are slightly over 2 because the query rounds
  USD to whole dollars and the volume is measured live on each run.
- **Scenario 3.** It moves everything but Defender, Microsoft 365, Azure and Entra ID to Auxiliary. Auxiliary is priced at
  the fixed rate in the query (0.1 USD a GB), not at `--price-per-gb`. This workspace has none of those four families, so
  its Analytics share is 0 and the scenario costs the same at both prices.
- **Default price.** At the default price the lab workspace's 7-day volume rounds to 0 GB and 0 USD, which is why the
  proof uses 30 days and a large price.

The report now states the price it used, above the scenarios table:

> Priced at USD 200 a GB into Analytics (entered by you), 30% reduction (the report's default) and 20% of raw events kept
> (the report's default). Auxiliary is priced at the Azure retail rate in the query.

assessment.json's `parameters.PricePerGB` reads `{"value": "200", "source": "entered by you"}`. With no option, the
source is "Azure Retail Prices API, eastus, the report's default".

## 2. Report layout

**The logos.** Both official lockups were rendered at 400 px in headless Chrome and their drawn pixels measured (`cli/lab/r12_report_render.py`).

- The black file, 1505x457, draws in x 100 to 1204 and y 86 to 298 of a 1317x400 box. It has a margin round the drawing.
- The white file, 790x150, draws to its edges.

At the same 40 px box, the white logo drew about 1.9 times as large. It now draws at the black drawing's height (21.2 px),
padded to the black box. The two headers, cropped side by side, match.

**Print.** The 1.2.0 lab report was printed in headless Chrome and the text read back from the PDF. Three of its 14 pages
ended in a heading whose table or cards were on the next page: Portability, "Detections and correlations this enables",
and a source card. With `break-after: avoid` on h2 to h4, `display: table` in print and rows and cards kept whole, the
same report prints 15 pages in each theme, and no page ends in a heading. All 30 printed pages and both full-page
screenshots were looked at.
