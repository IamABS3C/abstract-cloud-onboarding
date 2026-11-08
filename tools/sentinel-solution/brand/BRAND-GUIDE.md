# Abstract Security brand kit for the Microsoft Sentinel templates

Merged on `sentinel-unified-solution`: the hooks are wired (`merge/apply_hooks.py`, idempotent, paths updated to this layout) and every generator writes branded output. After changing a source, rebuild in this order: `build_content.py`, `build_forms.py`, discovery `build.py`, CCF `build.py`, then `az bicep build` for the solution. Decisions taken for this release: no not-affiliated sentence, support is the contact-us page and support@abstract.security, the kit's factual copy with the homepage tagline "A security data pipeline and agentic SIEM in one platform" (live site, re-checked 2026-11-08), no ™ or ®, the integration is not renamed, and the official mark keeps its gradient. Marketplace-only assets are not built.

The hooks below are kept for reference. The hooks call `apply_brand.brand_document()` inside each generator, so the generators write and compare branded output and their own currency checks pass. Files no generator owns (solution `createUiDefinition.json`, NOTICE) get `python3 apply_brand.py <folder>`, which is idempotent. Proved on copies at the commits named in the test output; do not run the hooks on another workstream's worktree.

**Do not** just run `apply_brand.py` over generated output and leave it: a rebuild deletes the brand and each package's "is current" check fails (content.json, the two form checks, discovery's payload check, by construction).

`tests/test_brand_merged.py` checks the branded surfaces of the committed packages; the generators' own `--check` modes prove they are current. The merge-time proof that apply_brand changes only display fields ran on copies on branch `sentinel-brand`. Generator constants that duplicate brand values and should point here at merge: `NAME` and the author and support dicts in `tools/sentinel-solution/build_content.py`; the pack's `logoUrl` default.

## What goes where

| Asset | Where |
|---|---|
| `assets/mark.svg` (4,636 B, official mark: gradient id made a UUID, coordinates rounded to 2 places) | Content hub `icon`, connector `logo`, `createUiDefinition` description. Inlined as a data URI by `apply_brand.py`. Not in workbook headers: the portal shows a data URI there as a broken image (measured 2026-11-08), so only the marketplace profile's https mark is put there. |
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
7. **Integration icon and name.** The Plus integration shows a Microsoft Sentinel shield and is named "Azure Sentinel ...". The shield follows Abstract's vendor-icon convention, and `check_placeholder_icon.py` flags the Abstract mark as the un-swapped placeholder, so replacing it with Abstract's mark would read as a placeholder. Microsoft's trademark page says not to use its logos, so legal should decide. Rename the integration with `--rename-integration` after product agrees; the literal "Azure Sentinel" also appears in connector steps that name the integration ("Abstract > Integrations > Destinations > Azure Sentinel").
8. **Workbook body copy.** Below the first item the Value & ROI workbook still says "volume & cost reduction" and calculates dollars from user inputs. The Competitive & TCO workbook (pack only) makes percentage claims. Product should review both. Full counts are in the test output under "report only".
9. **Rule names.** Mixed prefixes "Abstract Security - " and "Abstract - ". Not changed: names appear in incidents and the README. Rewrite before any marketplace submission (Microsoft's rule-name and description rules are in the audit table).

10. **Third-party notice wording.** The notice says Abstract is "not affiliated with, or endorsed by" Microsoft. If Abstract is in the Microsoft partner program or MISA, that sentence is wrong. Legal should confirm it on its own.

## Unproven rendering (check in the merged deployment)

- Data URI in Content hub `icon`, connector `logo`, `createUiDefinition` description and workbook `<img>` (Microsoft documents only the Logos URL route; published workbooks use https image sources).
- Workbook preview PNGs need real screenshots if the workbooks go to the gallery.
- SolutionMetadata `Logo` points at `Azure/Azure-Sentinel/master/Logos/AbstractSecurity.svg`, which returns 404 until a pull request to that repo merges. Only the packaging tool reads that file.
- `Set-MgApplicationLogo -ApplicationId <objectId> -InFile assets/entra-app-215.png -ContentType image/png` is the documented upload; Graph Bicep lists a `logo` string property whose accepted form is untested.
