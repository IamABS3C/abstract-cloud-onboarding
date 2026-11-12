# Sentinel wizards: one menu-driven portal wizard and a build dashboard on the guide

Date: 2026-11-11. Scope: the Sentinel templates only (decided by Matt). Two surfaces (decided by Matt): the Azure portal
and the public Sentinel playbook site.

## Why

Today a customer meets six Sentinel deployment routes, each with its own form or none, and every form shows every field.
Someone who only wants the read-only discovery scan still has to understand a data plane, an app grant and a content
pack. The ask: pick what you want from a menu and see only the fields that choice needs, in the portal and on the
guide, so the wizard feels like the product, not a parameter list.

## Goals

1. One **Deploy to Azure** wizard, "Abstract Security for Microsoft Sentinel", whose first tab is a menu:
   - Discovery only (read-only scan of an existing workspace)
   - Data plane only (workspace, DCE, DCR, table, role for the Abstract app)
   - Content only (rules, workbooks, playbooks into an existing workspace)
   - Data plane + content (recommended)
   - Everything (data plane + content + discovery)
   - Custom (tick the parts)
   Picking one hides every tab and field that choice does not use, and the deployment builds only those parts.
2. A setup-depth switch on the same first tab: **Recommended settings** (hides tuning fields, uses defaults)
   or **Show every setting**.
3. Every other Sentinel route gets the same treatment:
   - Discovery template: gets its first portal form (it has none), with the workspace picked from a live list.
   - Data plane (`azure-destination-sentinel`), app-by-script, content pack: the setup-depth switch, and live workspace
     pickers where they still ask for a typed name.
   - Push connector (CCF package): its first portal form, with a live list of Sentinel workspaces instead of typed
     workspace name and region.
4. A **Build your deployment** dashboard view on the playbook site (and its claude.ai artifact copy):
   - Left: a menu of every route (the six wizard choices, app-by-script, push connector, app-by-graph CLI,
     Logs Ingestion API by hand).
   - Middle: only the fields that route needs, with the same labels, defaults, allowed values and help text as the
     portal, plus the recommended/every-setting switch.
   - Right, live as you type: the Deploy to Azure button (opens the portal wizard and says which menu choice to pick),
     the `az` command, the PowerShell command, a downloadable `parameters.json`, Terraform `tfvars` where the route has
     Terraform, and the template's "creates / needs these roles / never touches" lists.
5. One Python module defines the routes, the fields each one shows, which are "recommended-hidden", and the label and
   help text of each field. `build_forms.py` and the dashboard view both import it, so they cannot drift. Parameter
   names, types, defaults and allowed values are read from each `template.yml`, never retyped.
6. Each menu choice also ships as its own preset form (`createUiDefinition.<choice>.json`, menu fixed to that choice),
   so a dashboard button opens exactly the wizard for that route with nothing to re-pick.

## Non-goals

- No templates outside Sentinel (Event Hub, sources, access) in this round.
- No new Azure resources or behaviour beyond the on/off switches the menu needs.
- No prefilled portal values from the dashboard. The portal cannot take values in the Deploy to Azure URL, so the
  dashboard hands over the menu choice in words and the CLI/parameter-file routes carry the values.
- No calls from the dashboard to Azure or Abstract. It runs offline, which also keeps it working in the artifact.

## Anti-goals (failure even if it works)

- A choice that hides a field the template still needs, so the deployment fails or silently uses a wrong default.
- The dashboard and the portal disagreeing on a label, default or allowed value.
- Breaking the proven one-deploy solution: its current "everything" deployment must produce the same resources.

## Constraints and what is decided

- The portal wizard is the solution template's form (`tools/sentinel-solution/form/build_forms.py`), extended, not a new
  launcher template. The solution already nests the data plane, content and discovery as modules. It gains two switches,
  `deployDataPlane` and `deployContent` (default true), so Discovery only and Content only are real. With the data
  plane off, the workspace must exist, and content/discovery read its name from the workspace choice.
- Today the solution passes only location, workspace name and tags to its discovery module. The discovery settings
  (days, device days, top tables, skip-text flags, workbook, send-to-Abstract with its SAS URL, role wait, a workspace in
  another resource group or subscription) are passed through, so Discovery only in the wizard equals the standalone
  discovery template.
- With the data plane off, every output that reads the data plane becomes conditional, and content and discovery take
  the workspace name from the workspace choice.
- Default parameter values do not change, so a deployment made without the form (CLI, Terraform) behaves exactly as it
  does today. That is proved with `az deployment group what-if` in the lab (Everything, before and after: no change),
  not by reading the template diff.
- Every output in the form is written `if(<choice uses it>, <control>, <literal default>)`, so the payload is right by
  construction whatever the portal does with hidden controls.
- Hiding (measured in the sandbox 2026-11-11, evidence `abstract-customer-os/report-output/sentinel-destination-2026-11-07/wizards/spike/`):
  `visible` on a whole tab is ignored, so the menu wizard keeps every tab. Each tab's fields sit in a Section that the
  menu hides, and an unused tab shows one line ("Not used by Discovery only. Go to Review + create."). A required field
  inside a hidden Section does not block Create (measured).
- To get a wizard with truly fewer tabs, each menu choice is also generated as its own preset form containing only
  its tabs. The dashboard's Deploy buttons open these.
- Every hidden field's output still sends a valid value (its default), so a hidden field can never block Create.
- The known "Review + create hangs if a tab was never opened" defect (measured on the Template Spec form) is retested on
  the Deploy to Azure link with tabs hidden.
- Brand: the existing form branding (`apply_brand.py`) and the playbook's theme and tokens. Light and dark.

## Proof before anyone is told it works

- Static: the existing form tests, arm-ttk's createUiDefinition tests, a new test that every route's visible fields
  cover every template parameter that route needs, and a test that the dashboard's field list equals the portal's.
- Sandbox: each form loaded in the Create UI definition sandbox; each menu choice clicked; screenshot per choice; the
  "View outputs payload" for each choice saved as evidence.
- The portal harness browser is signed in to a directory that cannot see the lab subscription, so "portal wizard
  proven" means sandbox renders and payloads per choice. Lab deployments run from the generated CLI commands, and the
  report says exactly that.
- Lab: the solution deployed in the AliensFault lab for Discovery only, Content only and Everything, from the generated
  CLI command; the lab resource group deleted afterwards.
- Dashboard: Playwright clicks every route and both depth settings, checks the generated `az` command against the
  template with `az deployment group validate` in the lab, and checks the downloaded `parameters.json` parses.

## Build order

1. Sandbox spike (throwaway): does `visible` hide a whole tab; what a hidden control sends; does Review + create hang
   with hidden tabs on the Deploy to Azure link.
2. The shared route definition.
3. The solution menu wizard and the dashboard view.
4. The discovery form.
5. The setup-depth switch on the data plane, app-by-script and content pack forms.
6. The push connector form.

## Left to the builder

Control types per field, tab order, wording of the menu descriptions (house style: plain, no slogans), dashboard
layout within the playbook's existing view shell.

## Release

Branch `sentinel-wizards` in `IamABS3C/abstract-cloud-onboarding`, PR, mirror publish and artifact update, each only
after Matt says go.
