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
`--keep-pct` to `discovery compare` and `discovery assessment`. On the command line they apply to that run only (flags
are never saved by a run). `settings new` or `settings save` with them writes `discovery.pricePerGb`, `reductionPct` and
`keepPct` to the settings file, and the menu's compare and assessment read those. The Pester tests are in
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
same report prints 15 pages in each theme, and no page ends in a heading. All 30 printed pages were looked at, and both
themes on screen in full-height screenshots (the page is 9,601 px tall; a first 9,000 px capture had cut the foot, so it
was retaken at 9,800 px).

## 3. One Abstract destination per family rule, live on QA1

This was run on QA1 only (vendor account IXu3wzoGTW, https://api.qa1.abstractsecurity.dev), with `cli/lab/r12_dest.sh`
and the served 1.2.2 installed into a temporary HOME.

- **The key.** It came from the keychain (service abstract-integrations-lab, account `profile:QA:api_key`; the account
  `profile:qa1:api_key` does not exist). It was read into an environment variable for each command and never printed or
  written. A search for the key afterwards found it in 0 files of the temporary HOME, the run folder, the reports and lab/r7.
- **QA1 reached.** Tailscale was up: `GET /v2/auth/` returned 200.

**Azure.** Every Azure object was made by the installed tool, in lab subscription 507fb9e4 (az account show):

- group abs-r12-dest-12101722, workspace abs-r12-dest-ws with Microsoft Sentinel, and Key Vault absr12d59af1e;
- app abs-r12-dest-app-12101722;
- `intake install --items intake,family-saas,family-cloud`, with vendors okta (family saas) and aws-cloudtrail (family
  cloud). This made the rules abstract-dcr, abstract-dcr-saas and abstract-dcr-cloud. Each family rule carries the tags
  abstract-lane-family and abstract-main-rule = abstract-dcr.

**Before.** QA1 listed **250** configurations, none named abs-r12-*.

**Install** (`abstract install --items abstract-key,destination`, with `abstract.active` false). It made three inactive
destinations, named as the template names them. Each was read back with GET:

| Name | Id | Rule id | Active |
|---|---|---|---|
| abs-r12-dest | aUTKZKcxYALpP2IaxdHxf | dcr-c36298ae… (abstract-dcr) | false |
| abs-r12-dest-cloud | sLYf0z1EczPJC6R72iDqr | dcr-be3c46ff… (abstract-dcr-cloud) | false |
| abs-r12-dest-saas | dbgQ5m8xIk3LD7vhYffSA | dcr-f2929dc1… (abstract-dcr-saas) | false |

- Each has its own rule's immutable id and the shared endpoint, tenant, client id and stream Custom-AbstractEventLogs_CL.
- The settings recorded `destinationId` and `familyDestinationIds` {cloud, saas}.
- QA1 then listed **253**. The only additions were these three ids; no other configuration was added, removed or changed.

**Install again** (`abstract install --items destination`). The tool printed "Update destination <id>" for all three and
made none. QA1 still listed **253**, with the same ids and no field changed.

**Status.** It reported `installed  3 of 3: abs-r12-dest (aUTKZKcxYALpP2IaxdHxf), off, rule abstract-dcr; abs-r12-dest-cloud
(...), off, rule abstract-dcr-cloud; abs-r12-dest-saas (...), off, rule abstract-dcr-saas`.

**Remove** (`abstract remove --items destination`). It deleted the three recorded ids, each after checking its name.

- Each id now returns 404.
- QA1 lists **250** again. The before and after id sets are identical: nothing added, removed or changed.
- The settings' `destinationId` is empty and `familyDestinationIds` is {}.
- No rule was touched on any tenant.

**Clean-up.**

- **Azure.** App deleted, then purged from Entra deleted items; group deleted (`az group exists`: false); Key Vault
  purged (`list-deleted`: 0). All of these are logged in created-objects.md.
- **QA1.** Nothing of this run remains.

**Seen, not changed.** The operator account has no Key Vault Secrets User on the vault the tool made, so the tool could not read its own
stored client secret (HTTP 403). Each destination run therefore added a new client secret to the app, two in this run.
That behaviour predates 1.2.2; the app was deleted afterwards.

## 4. Internal wording in the published files

Counted with `cli/lab/r12_wording.py` over the output of `python -m tools.templates.publish_destinations --out <dir>` (745
files), not over the source. PDF text is read with PyMuPDF; images and SVGs are skipped (the only `R<digit>` matches were
base64 inside SVG). The "Before" column was counted with PDFs skipped; the final count includes them. The playbook PDF
(docs/public/sentinel-guide, shipped by the templates mirror) held "lab run" 6 times and "lab workspace" once before its
reprint, and 0 after.

| Pattern | Before | After |
|---|---|---|
| `round N` | 30 in 14 files | 0 |
| `evidence N`, `lab evidence`, `evidence content-hub-install.json` | 41 in 25 files | 0 |
| `lab workspace` | 3 in 2 files | 0 |
| `lab subscription / tenant / run / group` | 14 in 1 file | 0 |
| `cli/lab/` paths | 2 in 1 file | 0 |
| `the lab`, `the lab's` | 96 in 20 files | 59 in 1 file |
| `defect N`, `abs-rN-` names | 0 | 0 |

**What remains, an open decision.** The 59 remaining `the lab` matches are all in the walkthrough's walkthrough.json. They are the guide's
own provenance vocabulary, which is shown to readers on purpose: the tag "Run in the lab" on blocks that ran end to end, and
the sentences that explain that tag. Changing that label is a wording decision for the guide and was left alone.

**What changed.**

- Comments in AbstractSentinel.psm1 (from cli/src), main.bicep (solution and data plane), app-script.bicep,
  the app-by-script template, sentinel-table-wait.bicep and .sh, and sentinel-content-hub-install.sh.
- abstract-destination.bicep's forceUpdateTag description.
- Text in rerun-contract.json ("description", two "how"), native-vendors.json's description and ReleaseNotes.md's 4.1.2
  row.
- The assessment catalog's two `expect_empty` strings, which now say "this workspace".
- The walkthrough's `why_unverified` text and three manual-step sentences, the ARM guide's parameters note, and a CSS
  comment in the guide pages.

**No behaviour changed.** No value, name, parameter or logic changed: only comments, descriptions and prose.

**The template hash.** The solution template's sha256 changed from 3c76cdfd… (1.2.1) to 6033ea6c…, because the
`@description` text and the scripts loaded into the template are part of it. So the ARM proofs below were run again.

## The solution template changed: ARM proofs on 6033ea6c…

These were run with `cli/lab/r12_arm.sh`, in the lab subscription. Every group and app was deleted and read back as gone,
and all are logged in created-objects.md.

- **ARM guide what-if** (abs-r12-whatif-12101738, a workspace with Sentinel). The result was Succeeded with Create 69 and
  Ignore 2, the same as 1.2.1. It is recorded in `tools/sentinel_guides/arm_proof.json` and the ARM guide was rebuilt.
- **Fresh install** (abs-r12-v122-12101738, a new workspace). The what-if listed Create 103. The deployment Succeeded, and
  the read-back (`r7_verify.py readback`) found **TOTAL 106 of 106**: every Create plus the three playbook grants.
- **Over the published 1.2.1 template** (abs-r12-v122u-12101738). The 1.2.1 template (sha256 3c76cdfd…, read from the
  tag abstract-sentinel-v1.2.1) was deployed first and Succeeded in 522 s. The 1.2.2 template was then deployed over it.
  Its what-if listed Modify 88, NoChange 15 and Ignore 1, with no Create and no Delete. It Succeeded in 339 s.

## 5. Version and pictures

**Version.** VERSION is 1.2.2, with its CHANGELOG section. The rebuild ran in this order: tools/sentinel-ccf/build.py,
lab/r7/regen.sh, then the guide builders. `generate --check` reports 0 stale.

**Pictures.** They were retaken from the served 1.2.2 build, installed into a temporary HOME and captured in a pty. The
lab names were swapped for neutral ones in the text before drawing, as for the 1.2.0 pictures.

- docs/public/sentinel-walkthrough/shots/installer-start.webp
- docs/public/sentinel-discovery/shots/installer-start.webp
- docs/public/sentinel-walkthrough/shots/installer-report.webp, the HTML run report of a read-only `diagnose` on the lab
  workspace. It also showed the version (1.2.0). OCR of all 211 guide pictures finds a version string in no other picture (the
only other 1.x.x matches are values inside a Check Point log in logs-checkpoint.webp).

The report's "Templates from" line shows the release address `.../abstract-sentinel-v1.2.2/...`, put in place of the
local server address. That tag does not exist yet.

**Checks.** Each picture was looked at. OCR and shots_old_names.py report 3 images read, old names 0, lab identifiers 0,
unmasked GUIDs 0, and "1.2.2" found 4 times.

**PDFs.** These were reprinted:

- the walkthrough's five PDFs (print_pdfs);
- Discovery's three PDFs;
- the playbook PDF (tools.sentinel_playbook.print_pdf). It held "lab run" 6 times and "lab workspace" once; it now holds 0
  of each.

The installer PDF's start page shows the 1.2.2 banner.

**The walkthrough.** Its installer destination step no longer tells the reader to create each family rule's destination
by hand. The step now says the preview shows one destination per rule, named with the family, and that a rerun updates
them. The item's help in the installer says the same.

## 6. As a customer, from the served 1.2.2

This was run with `cli/lab/r12_customer.sh`, on the build of f154891a, the last change to an installer file: the
served manifest.json is byte-identical to the committed one. Each part ran in its own temporary HOME, with HOME, ABSTRACT_SENTINEL_HOME, PSModulePath, XDG_* and
TMPDIR inside it. No test or pwsh of this session was running at the same time.

1. **Install.** install.sh was downloaded from the served build to a file and run. It printed "Installed
   abstract-sentinel 1.2.2 (every file matched its sha256)", and `version` printed 1.2.2.
2. **Update.**
   - 1.2.1 was installed from its public tag: install.sh of abstract-sentinel-v1.2.1 from GitHub, checked against the
     release. `version` printed 1.2.1.
   - `update --yes --non-interactive --base http://127.0.0.1:<port>` printed "Version 1.2.2 is available" and "Installed
     1.2.2". `version` then printed 1.2.2. Both 1.2.1 and 1.2.2 are in the module folder, as designed.
3. **Read-only discovery** on abstract-sentinel-solution-lab, 7 days, from the updated install:
   - `discovery assessment` wrote 113 files: the CSV and JSON of each query, and index.json;
   - `discovery compare` wrote assessment.html and assessment.json, priced at the defaults.
4. **The real home folder.** These are the files changed under the real HOME during the run, outside ~/Library, ~/.azure
   (the Azure CLI's sign-in, by design), ~/.claude and this checkout:
   - **0** have an abstract-sentinel or AbstractSentinel name;
   - the rest belong to other programs on this Mac: zest, docker buildx, gemini, codex, ~/.claude.json and the session's
     safety-net log;
   - none is under ~/.local, ~/.config, ~/.cache or ~/Documents.

## Outside the destinations publish (not changed)

The same counter was also run over the templates mirror (`python -m tools.templates publish --out <dir>`). That mirror is
the other public repository, and it was not in this release's scope. Its matches are mostly the same provenance labels,
"Run in the lab" and "Lab workspace" captions:

- "the lab": 115 in 6 files, including sentinel-manual/index.html (41) and sentinel-guide/index.html (22);
- "lab workspace": 17 in 2 files, mostly picture captions in the playbook PDF;
- one comment each in tools/gcp-guided-setup/abstract-gcp-setup.sh ("measured on the lab organization") and
  docs/azure/GUIDE.md.

"round N" and "evidence N" are at 0 there too.
