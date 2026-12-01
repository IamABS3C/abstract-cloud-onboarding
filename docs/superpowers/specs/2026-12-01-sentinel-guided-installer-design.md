# Guided installer for Abstract Security for Microsoft Sentinel — design

Approved by the owner on 2026-12-01 ("yes, build it"). Status: to build.

## Why

The solution template is already the single front door, built from nested modules (data plane, content, discovery,
lane-family rules, playbook grants). Its routes today are a Deploy to Azure form, `deploy.sh`, Bicep and Terraform, and
`scripts/connect-abstract.sh` creates the Abstract destination from the deployment's outputs. What is missing is one
guided tool that a customer's Azure engineer can run in Azure Cloud Shell or locally, that checks first, recommends from
what the workspace already holds, lets them go from three questions to every setting, previews, deploys, verifies, and
writes down every value Abstract needs. The owner asked for it to be the easiest route and the most customisable one.

## Goals

- One PowerShell 7 script, `Install-AbstractSentinel.ps1`, in `templates/azure/azure-destination-sentinel-solution/scripts/`,
  that runs unchanged in Azure Cloud Shell (PowerShell) and on a workstation with the Azure CLI signed in.
- It deploys the existing solution template (`azuredeploy.json`, the compiled `main.bicep`); it never carries its own copy
  of any resource definition. Every parameter it offers is read from `azuredeploy.json` at run time (name, type, default,
  allowed values, description), so a template change cannot leave the script behind.
- Levels: Quick (recommended values, three questions: subscription, workspace, app), Standard (the main choices: ASIM,
  lake, vendors, lane families, content switches, Key Vault), Advanced (every parameter of the template, grouped by
  module, each with its description and the recommended value marked), Answers file (replay a saved run).
- Non-interactive mode for pipelines: `-AnswersFile <path> -NonInteractive`, exit codes, no prompts.
- Re-run safe: before a deployment with content on, it reads the analytics rules enabled in the workspace now and keeps
  them in `enabledAnalyticsRules` unless the user changes them (the 2026-12-01 lab incident: a redeploy with the
  default `[]` turned six rules off). Same for automation rules (`enableAutomationRules`).
- Records: writes three files to an output folder (default `./abstract-sentinel-<workspace>-<UTC timestamp>/`):
  - `abstract-sentinel-settings.json`: every value Abstract needs, never a secret: tenant id, client id, Data
    Collection Endpoint URL, main rule immutable id and stream name, one entry per lane-family rule (name, immutable id,
    stream), workspace id and resource id, Key Vault secret URI when used, template version and release tag;
  - `abstract-sentinel-summary.md`: the same in plain words, one page, to hand to Abstract;
  - `abstract-sentinel-answers.json`: every choice made, to replay with `-AnswersFile`.
- Optional last step: create or update the Abstract destination by calling `connect-abstract.sh` (or its logic) with the
  recorded values, only when the user asks and supplies the Abstract API key from Key Vault or the environment.

## Steps the script runs, in order

1. Preflight: Azure CLI present and signed in; tenant and subscription (pick from a list); the signed-in identity's role
   on the target scope and whether it is enough for each step (Contributor for resources, Owner or User Access
   Administrator for role assignments, Application Administrator or equivalent to create the app); the
   Microsoft.Insights, Microsoft.OperationalInsights, Microsoft.SecurityInsights and Microsoft.OperationsManagement
   providers registered (offers to register); region.
2. Discover: workspaces with Microsoft Sentinel in the subscription; for the chosen one, existing Data Collection
   Endpoints and Rules (and whether a family rule name is taken by something this solution did not make, the same check
   `deploy.sh` runs), tables that already hold data (from `Usage` over 30 days), installed Content hub solutions,
   enabled analytics and automation rules. Read-only.
3. Recommend: rules computed from the discovery, each printed with its reason, for example: lane families for the tables
   the workspace already fills; ASIM on with `excludeAsimFromAbstractTable`; a lake table for network categories; a
   warning when the chosen lanes would put more than 20 dataflows on one rule. Recommendations are data in the script
   (one table of rule, condition, suggestion, reason), so they are unit-tested.
4. Choose: by level, as above. Every prompt shows the parameter's description from the template and its recommended
   value; Enter accepts it.
5. App: use an existing app (client id) or create one (Microsoft Graph via `az ad app create` / `az ad sp create`),
   create a client secret and put it in Key Vault (new or existing); the secret is never printed or written to a file.
6. Preview: `az deployment group what-if` with the chosen parameters; print the summary of creates, modifies and deletes;
   ask before deploying (skipped with `-NonInteractive` only when `-Yes` is given).
7. Deploy: `az deployment group create`; on the known first-deploy `InvalidOutputTable` refusal on a brand-new
   workspace, wait three minutes and deploy once more (as `deploy.sh` does).
8. Verify: send one test event through the Logs Ingestion API with the new app (or the signed-in user when allowed),
   query the target table until it arrives or a timeout passes, and check `DCRLogErrors` for refusals. Print each
   result as pass, fail or skipped with the reason.
9. Record: write the three files; print where they are.

## Non-goals

- No parsing, no resource definitions, no ARM or Bicep inside the script.
- No Bash twin in this round (Cloud Shell offers PowerShell; `deploy.sh` stays for Bash users).
- The Deploy to Azure form is not made more guided; Microsoft owns that form.

## Constraints

- PowerShell 7.2 or later; Azure CLI 2.60 or later; no Az PowerShell modules required (Cloud Shell has the CLI).
- Never print or write a secret. Never write outside the output folder and the target resource group, except the app
  registration when the user chooses to create it.
- Plain wording in every prompt; no slogans; the same honest-wording rules as the public guide.
- Tests: pytest drives `pwsh` against pure functions (parameter loading from `azuredeploy.json`, recommendation rules,
  answers-file round trip, settings-file shape, the enabled-rules carry-over) with the Azure CLI replaced by a fake that
  replays recorded JSON. They run in the dev-container CI job, which has pwsh 7.6.2; locally pwsh is broken on the
  owner's Mac, so they skip there with that reason.
- The template README and the public guide gain a "Guided installer" section generated by the existing builders.

## Left to the builder

Prompt layout, colours, function names, the output folder name, and how the fake Azure CLI is wired in tests.
