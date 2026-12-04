# Abstract Security brand kit for the Microsoft Sentinel templates

Merged on `sentinel-unified-solution`: the hooks are wired (`merge/apply_hooks.py`, idempotent, paths updated to this layout) and every generator writes branded output. After changing a source, rebuild in this order: `build_content.py`, `build_forms.py`, discovery `build.py`, CCF `build.py`, then `az bicep build` for the solution. Decisions taken for this release: no not-affiliated sentence, support is the contact-us page and support@abstract.security, the kit's factual copy with the homepage tagline "A security data pipeline and agentic SIEM in one platform" (live site, re-checked 2026-11-08), no ™ or ®, the integration is not renamed, and the official mark keeps its gradient. Marketplace-only assets are not built.

The hooks below are kept for reference. The hooks call `apply_brand.brand_document()` inside each generator, so the generators write and compare branded output and their own currency checks pass. Files no generator owns (solution `createUiDefinition.json`, NOTICE) get `python3 apply_brand.py <folder>`, which is idempotent. Proved on copies at the commits named in the test output; do not run the hooks on another workstream's worktree.

**Do not** just run `apply_brand.py` over generated output and leave it: a rebuild deletes the brand and each package's "is current" check fails (content.json, the two form checks, discovery's payload check, by construction).

`tests/test_brand_merged.py` checks the branded surfaces of the committed packages; the generators' own `--check` modes prove they are current. The merge-time proof that apply_brand changes only display fields ran on copies on branch `sentinel-brand`. Generator constants that duplicate brand values and should point here at merge: `NAME` and the author and support dicts in `tools/sentinel-solution/build_content.py`; the pack's `logoUrl` default.

## Logo rule: full lockup wherever it fits

Decided by Matt on 2026-11-08 and enforced by `tests/test_brand_merged.py` (a wordmark surface that carries only the mark fails).

- **Full lockup (wordmark)**: every createUiDefinition / uiFormDefinition Basics header, workbook headers, READMEs, the discovery report header. Use `abstract-logo-black.svg` on light backgrounds and `abstract-logo-white.svg` on dark ones, both byte copies of the official files, never redrawn.
- **Icon-only mark** (`assets/mark.svg`): square or small slots only: the Content hub icon, the connector tile logo, the Entra app logo, the integration icon.
- **Forms and workbooks**: the official `abstract-logo-black.svg` on a white plate (`hosting.formLogoFile`, `formPlateStyle`), 64 px in the workbook header (Matt, 2026-11-12 for forms and 2026-11-25 for workbooks: the white-background logo, larger). The plate keeps it legible in the portal's dark theme. The solution's form Basics header is a markdown image, which cannot be sized. `hosting.logoFile` and `plateStyle` (the white lockup on a `#060608` plate) are kept for dark surfaces only. The files themselves are unchanged.
- **READMEs**: a `<picture>` that serves the white lockup to GitHub's dark theme and the black one to the light theme.
- **Not possible, measured 2026-11-08**: the Content hub description strips `<img>` from `descriptionHtml` (no logo shown), and the connector `descriptionMarkdown` refuses `<img>` ("Description Markdown can not contain the following tags: ... img") while a markdown image cannot be sized (it renders full width). Neither carries a logo.

## What goes where

| Asset | Where |
|---|---|
| `assets/mark.svg` (4,636 B, official mark: gradient id made a UUID, coordinates rounded to 2 places) | Measured in the portal on 2026-11-08: a data URI renders in the connector tile and as a bare `contentPackages.icon` value (Content hub uses `icon` as an `<img src>`; an `<img>` string there was blank), so those two keep the data URI. A data URI renders blank in a form description and broken in a workbook text item, so those load an https copy of a lockup: `apply_brand.py --sync-logos templates/azure` writes byte copies of `abstract-logo-black.svg` and `abstract-logo-white.svg` into every Azure template folder with a form or workbook (and deletes any old `abstract-mark.svg`), and brand.json `hosting` builds the mirror URL `raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/<id>/abstract-logo-black.svg`. `scripts/generate_assets.py` regenerates mark.svg and every PNG from `assets/official-mark.svg` (the official mark, vendored byte for byte); `tests/test_brand_assets.py` checks mark.svg stays within 0.006 of it. |
| `assets/partner-large-300.png`, `partner-medium-90.png`, `partner-small-48.png` | Partner Center offer listing (Marketplace media). Transparent. |
| `assets/entra-app-215.png` (solid #060608) | Entra app logo. The solution template's CreateWithScript app script uploads a byte copy (`templates/azure/_modules/sentinel-app-logo.png`); otherwise upload it per tenant. |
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
8. **Workbook body copy.** The solution ships one workbook, Abstract Security for Microsoft Sentinel, with eight tabs; its dollar figures are labelled estimates at list price. The separate content-pack template still carries the older Pipeline Overview, Value & ROI and Competitive & TCO workbooks; product should review their copy. Claim words left in display fields are printed by `tests/test_brand_assets.py` (report only).
9. **Content item names.** Since 2026-12-03 every analytics rule, hunting query and automation rule is named "Abstract Security - <Name>", and playbook titles and incident comment headings use the same form. Rule ids, Logic App names and file names did not change.

10. **Third-party notice wording.** The notice says Abstract is "not affiliated with, or endorsed by" Microsoft. If Abstract is in the Microsoft partner program or MISA, that sentence is wrong. Legal should confirm it on its own.

## Forms

Every Azure portal form (9 `createUiDefinition.json`, 4 `uiFormDefinition.json`, and the solution's Template Spec form) opens Basics with the hosted mark at 75 px, the template.yml title, and brand.json `forms.templates.<id>.description` (the tagline and the template.yml summary), and ends Basics with the `abstractSupport` InfoBox (support@abstract.security and the contact page). `apply_brand.py --forms templates/azure` brands the authored forms; `build_forms.py` brands the generated ones through the same function. Outputs and every other element are untouched. `tools/templates/tests/test_form_brand.py` fails if a form lacks any of the four or would change on a rebrand.

## Rendering measured and still unproven

- Measured 2026-11-08 (lab evidence 65 and report-output brand2 shots): data URI renders in the connector `logo` and as a bare Content hub `icon`; renders blank in a `createUiDefinition` description; broken in a workbook text item. An https SVG from raw.githubusercontent.com renders in a form description (markdown and `<img>`; only `<img width height>` sizes it).
- Content hub still shows a DEPRECATED badge on the installed package: `isDeprecated` is not stored on an installed package and the package has no catalog record. Only a Content hub listing removes it.
- The https copies resolve only once the mirror publishes the template folders: re-check each surface after publishing.
- Workbook preview PNGs need real screenshots if the workbooks go to the gallery.
- SolutionMetadata `Logo` points at `Azure/Azure-Sentinel/master/Logos/AbstractSecurity.svg`, which returns 404 until a pull request to that repo merges. Only the packaging tool reads that file.
- `Set-MgApplicationLogo -ApplicationId <objectId> -InFile assets/entra-app-215.png -ContentType image/png` is the documented upload; Graph Bicep lists a `logo` string property whose accepted form is untested.
