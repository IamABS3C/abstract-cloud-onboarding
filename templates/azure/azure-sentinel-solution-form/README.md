# Guided portal form for Abstract Security for Microsoft Sentinel

The solution's `mainTemplate.json` needs a guided form so a customer gets dropdowns, live lookups and a new-or-existing choice for each resource. These files are that form.

| File | What it is |
|---|---|
| `createUiDefinition.json` | **Primary.** The form behind the Deploy to Azure button (`/createUIDefinitionUri/`). Goes in `azure-sentinel-solution/` in place of the current file. |
| `uiFormDefinition.json` | The same form in Form view, for a Template Spec. Fallback for a customer who cannot reach the public file. |
| `templateSpec.installer.json` | One ARM template that creates that Template Spec with its form. Needs no CLI and no URL. |
| `build_forms.py` | Generates all three from one definition. Edit this, never the JSON. |
| `tests/test_forms.py` | Static checks. Each one is a defect that really happened. |

Every claim below is labelled **measured** (run in the AliensFault lab on 2026-11-08), **documented** (Microsoft Learn, read 2026-11-08) or **inferred**.

## Why createUiDefinition is the primary format

Documented: both formats support every control this form uses (`ArmApiControl`, `ResourceSelector`, `ServicePrincipalSelector`, multi-select `DropDown` with item descriptions, `InfoBox`, `TagsByResource`), so control support does not separate them.
- [Elements for createUiDefinition](https://learn.microsoft.com/azure/azure-resource-manager/managed-applications/create-uidefinition-elements)
- [Elements for Form view](https://learn.microsoft.com/azure/azure-resource-manager/templates/form-view-elements)

The tie-break is the repository: `tools/templates/model.py` (`PORTAL_FORM`) requires `createUiDefinition.json` for a resource-group template, and `links.py` then builds `/createUIDefinitionUri/`. The Form view file exists because a Template Spec only accepts Form view.

## What a customer sees (measured)

**Deploy to Azure button, and Template Spec Deploy.** The portal first asks "Do you trust the authors code?". It appears on both routes, so it is triggered by the form's ARM calls, not by where the file is hosted.
- *Yes, I trust the authors*: the guided form with live lookups.
- *No, I don't trust the authors*: the portal falls back to the plain parameter form (tabs Basics and Review + create only). The deployment still works; only the guidance is gone.

Put that prompt in the customer guide so it is expected. The mirror's raw host answers `access-control-allow-origin: *` (measured), so CORS will not block the button; the deep link itself was measured against a lab storage URL, not the mirror, which has not been published.

**Without a public URL.** Two routes, both ending at *Template specs > the spec > Deploy*:

Portal only, no CLI (the file loads in the editor, measured; **Save** did not advance under browser automation, so the portal steps after Load file are unproven. The same file deployed through `az deployment group create` created the spec, measured):
1. Deploy a custom template > Build your own template in the editor > Load file > `templateSpec.installer.json` > Save.
2. Choose a subscription and resource group for the Template Spec, then Review + create > Create.
3. Open Template specs > `abstract-sentinel-solution` > Deploy.

Cloud Shell, with the two files uploaded (Manage files > Upload):

```bash
az group create -n abstract-templates -l eastus && az ts create -n abstract-sentinel-solution -v 1.0.0 -g abstract-templates -l eastus --template-file mainTemplate.json --ui-form-definition uiFormDefinition.json --yes
```

Template Spec size limit is about 2 MB ([documented](https://learn.microsoft.com/azure/azure-resource-manager/bicep/template-specs-known-issues)); this one is well under it. A Template Spec is shared through Azure RBAC ([documented](https://learn.microsoft.com/azure/azure-resource-manager/templates/template-specs)), so one in Abstract's tenant is not reachable by a customer unless their user is a guest there. The customer creates it in their own subscription instead.

## What works

Measured through the real Deploy to Azure deep link (files served from a lab storage account by SAS URL), the Template Spec Deploy blade, and the two sandboxes. The Create UI definition sandbox's **View outputs payload** shows the exact values sent to the template; the Form view sandbox has no such link, so its values were read from a debug copy of the form that printed each output on the page:

- Workspace: new, or a dropdown of the workspaces in the chosen resource group that run Microsoft Sentinel (Azure Resource Graph), each with region, retention and pricing tier. The region of the existing workspace is taken from it, so no region box.
- DCE and DCR: new or existing, listed live. A new name that already exists is refused with a collision message. An existing rule not created by this solution raises an error box, because deploying replaces its streams and dataflows.
- Abstract app: `ServicePrincipalSelector` searching enterprise applications. Output `principalId` is the service principal Object ID (checked against `az ad sp show`). Manual Object ID and Skip are also offered.
- Key Vault: pick a vault, then a secret listed through ARM (names and URIs only). The output adds `?api-version=7.4`, which the playbooks need.
- ASIM: multi-select with one description per schema. Store-once. Lake: table name, categories (list plus free text), retention, and a warning if the table exists on the wrong plan.
- Native vendors: multi-select, with live status of the vendor's table and its Microsoft solution in the workspace.
- A running count of DCR dataflows against Azure's limit of 20.
- The automation-rule option checks for the role assignment it needs on the resource group.
- Every control a customer fills in has a tooltip stating what it does, when to change it, the consequence and the portal path (`tests/test_forms.py` enforces this; the selector's per-field tips are the exception).
- All 32 template parameters are set.

## Defects in the current createUiDefinition.json (measured)

It renders without error in the sandbox. It still sets only 26 of the template's 32 parameters: `tags`, `dataCollectionEndpointName`, `dataCollectionRuleName`, `customTableRetentionDays`, `lakeRetentionDays` and `lookbackHours` are never set. The workspace name and its region are typed by hand, with no lookup and no check that Sentinel is on. There is no DCE or DCR choice, so a name collision is invisible until deployment. Its Key Vault placeholder has no `?api-version`, which the playbooks call as written. `tests/test_solution.py` also asserts its five-step order, so it fails when this form replaces it.

## What does not work, or is unproven

- **Registering a new app through the selector is unproven.** The dialog opens and fills, but **Register** was never clicked: it writes to the Entra directory, outside the approved lab scope. Whether that path creates the enterprise application the role needs is unknown. Until it is tested, tell customers to pick an existing app.
- The selector always shows a client-secret box. The template ignores it, and the label says so. It cannot be hidden.
- **Review + create** runs only the form's own validation: a missing value disables **Create** and shows "Validation failed" (measured). No ARM preflight call was seen before **Create**. No deployment was run from the portal: **Create was never clicked**. Instead the exact outputs of both scenarios were validated with `az deployment group validate`, which returned Succeeded (measured). Validation is not a deployment, so a runtime failure such as the InvalidOutputTable first-run trap is still possible.
- A "Use existing" list that comes back empty offers only a placeholder. A required text box (it cannot be satisfied) appears beside it, so Create stays disabled (measured). Without it the form would pass and send an empty name.
- The native-vendor list has one entry (Okta), because the template's catalog has one.
- A console message "Null value referenced" is logged while the form loads, before a resource group is chosen. Outputs were correct in both scenarios, so it is treated as benign (inferred).

## Form-language traps (measured)

These cost a form that would not open. `tests/test_forms.py` guards them.

| Trap | Effect | Fix used |
|---|---|---|
| No `union()` function | `Unknown function 'union'`, form fails to load | Join JSON arrays as text |
| Bracket indexing, `x['a/b']` | Form fails to load | Cut the object out of `string(x)` |
| `if()` evaluates both branches | `parse('')` fails: "Unexpected end of JSON input" | `parse(if(...))`, never `if(..., parse(...))` on cut text |
| `first([])` is null, and a member of null fails | "Root object is null in path reference" | `coalesce(first(...), parse('{}'))` |
| Resource Graph returns booleans as `1`/`0` | `equals(x, true)` is always false | Project `"yes"`/`"no"` strings |
| `kind` as a column name in a Resource Graph `project` | `ParserFailure` at the `=` | Rename the column |

## Evidence

Screenshots and `manifest.json`: `report-output/sentinel-destination-2026-11-07/guide/shots-src/form/` in abstract-customer-os. Lab identities are scrubbed in the DOM before each capture.

Regenerate: `python3 build_forms.py`. Check: `python3 tests/test_forms.py`.
