# Abstract Security brand kit for the Microsoft Sentinel templates

One rule: **`python3 apply_brand.py <template-folder>` runs last in every build.** Generated files (`content.json`, `azuredeploy.json`, the forms, the CCF packages) are overwritten by a rebuild, so the build that regenerates them must run this after, or `build_content.py`/`build_forms.py` must call it (`--check` then compares against the branded output). `python3 tests/test_brand.py` proves a run changed only display fields. Tests make copies from each worktree HEAD under `.work/` (gitignored); delete that folder when finished.

## What goes where

| Asset | Where |
|---|---|
| `assets/mark.svg` (4,636 B, official mark: gradient id made a UUID, coordinates rounded to 2 places) | Content hub `icon`, connector `logo`, workbook header, `createUiDefinition` description. Inlined as a data URI by `apply_brand.py`. |
| `assets/partner-large-300.png`, `partner-medium-90.png`, `partner-small-48.png` | Partner Center offer listing (Marketplace media). Transparent. |
| `assets/entra-app-215.png` (solid #060608) | Entra app branding, uploaded per tenant. Not done by the templates. |
| `assets/integration-icon-300.png` | Only if Abstract decides integrations should show Abstract's mark. |
| `assets/abstract-logo-black.svg` / `-white.svg` | README and report headers. Byte-for-byte official copies; never send these to a size-limited surface. |

Names and copy live in `brand.json`. Do not edit a description in a template: change `brand.json` and re-run. Use **Abstract Security** as publisher, **Abstract Security for Microsoft Sentinel** as the solution name, Microsoft Sentinel, Microsoft Defender and Microsoft Entra ID as written. "Azure Sentinel" appears only as the literal name of the Abstract integration.

Every sentence in the descriptions maps to a file in `brand.json` `claims`. Do not add reduction, cost or ingest percentages: the discovery report itself calls them scenario inputs, and the lab did not measure them.

Never change, in any file: `solutionId`, `packageId`, `contentId`, `publisherId`, `offerId`, `version`, `firstPublishDate`, the `appDisplayName` default (`APP_NAME` is the app-by-script idempotency key), DCR and DCE name defaults, `hidden-*` tags, Logic App names.

## Profiles

`--profile private` (default) inlines the logo as a data URI and has no GitHub reference: use it for Deploy to Azure, Template Specs and private installs. `--profile marketplace` points `icon` and the `createUiDefinition` image at `Azure/Azure-Sentinel/.../Logos/AbstractSecurity.svg`, which Microsoft requires for a Content hub submission; `mark.svg` is the file to submit there.

## Needs a human decision

1. **Trademark wording.** Abstract's public pages carry no TM or R on any mark and no legal entity name was found, so none is used. Marketing or legal should confirm, and confirm the Microsoft/Okta/CrowdStrike notice in `brand.json`.
2. **Name "for Microsoft Sentinel".** Microsoft's Partner Center guidance prescribes the alias `<Company> <Product> for Microsoft Sentinel`; its general trademark page says not to use Microsoft's brand in a product name. Legal should read both.
3. **Support.** `support@abstract.security` is the existing value and is unverified. `support.link` was the bare homepage; it is now the live contact page. Marketing or CS should name a support portal if one exists. No phone is shown; Partner Center needs one, entered there.
4. **Category line.** The live homepage title says "Composable SIEM Platform" and the hero says "A security data pipeline and agentic SIEM in one platform"; the June deck memory says "AI-Gen, Composable SIEM". Descriptions avoid all of these. Marketing should say which is current.
5. **Gradient in the mark.** Partner Center says keep logos flat and avoid gradients; the official mark has one. Keep the mark unmodified unless design supplies a flat variant.
6. **Hosting of the Deploy to Azure button.** `tools/templates/links.py` `MIRROR` points at a personal GitHub account. Set an Abstract-owned host and regenerate; this tool does not touch README links.
7. **Integration icon and name.** The Plus integration shows a Microsoft Sentinel shield and is named "Azure Sentinel ...". That follows the vendor-icon convention in Abstract's integrations, but Microsoft's trademark page says not to use its logos. Decide the icon, then rerun with `--rename-integration`.
8. **Workbook body copy.** The Value & ROI workbook still says "volume & cost reduction" below the first item and calculates dollars from user inputs. Product should review it. The Competitive & TCO workbook stays in the content pack only.
9. **Rule names.** Mixed prefixes "Abstract Security - " and "Abstract - ". Not changed: names appear in incidents and the README. Rewrite before any marketplace submission (Microsoft's rule-name and description rules are in the audit table).

## Unproven rendering (check in the merged deployment)

- Data URI in Content hub `icon`, connector `logo`, `createUiDefinition` description and workbook `<img>` (Microsoft documents only the Logos URL route; published workbooks use https image sources).
- Workbook preview PNGs need real screenshots if the workbooks go to the gallery.
- `Set-MgApplicationLogo -ApplicationId <objectId> -InFile assets/entra-app-215.png -ContentType image/png` is the documented upload; Graph Bicep lists a `logo` string property whose accepted form is untested.
