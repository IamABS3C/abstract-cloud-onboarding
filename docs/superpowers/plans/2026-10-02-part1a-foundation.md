# Part 1A — Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Safeguard the current state, then build the dev container and the template tooling (contract, parameter checks, generators, linters, mirror publisher, CI) that every later port uses, so that a template is "one folder with a `template.yml`" and CI enforces the standard.

**Architecture:** A small Python package `tools/templates/` reads every folder under `templates/<cloud>/` that contains a `template.yml`, validates it against a JSON Schema plus cross-field rules, checks each format's parameters against the declared ones, regenerates derived files (`azuredeploy.json`, parameter examples, README), runs each cloud's linters, and assembles the public mirror. Folders without a `template.yml` (today's layout) are ignored, so the old and new layouts coexist until each cloud is ported. Everything runs in one dev container that CI also uses.

**Tech Stack:** Python 3.12 (PyYAML, jsonschema, python-hcl2, pytest), Bicep CLI 0.47.16 via `az`, ARM-TTK, cfn-lint, cfn-guard 3, Terraform 1.15.8, TFLint 0.64.0, ShellCheck, Node 22 + pnpm 11.6.0, Docker dev container (DevPod / Codespaces / Claude cloud environments), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-10-02-consolidation-and-template-standard-design.md`

Later plans (written after this one lands): 1B Azure port, 1C AWS port, 1D GCP port, 1E canaries and cutover.

## Global Constraints

- One folder per template: `templates/<cloud>/<template-id>/`, recognised only by the presence of `template.yml`.
- Id pattern: `<cloud>-<role>-<what>[-<scope>]`, lower case, hyphens; the id equals the folder name.
- Roles: `foundation`, `source`, `access`, `destination`, `monitoring`, `archive`.
- Titles: sentence case, six words at most; no "Abstract".
- Formats — Azure: `bicep`, `arm`, `portal-ui`, `script`, `terraform`; AWS: `cloudformation`, `launch-stack`, `script`, `terraform`; GCP: `terraform`, `script`, `cloud-shell`. Terraform for AWS/Azure only on request.
- Generated files are never hand-edited: `azuredeploy.json`, `parameters.example.json`, `terraform.tfvars.example`, `README.md`, the public mirror.
- Public mirror: `IamABS3C/abstract-cloud-templates`, branch `main`; Cloud Shell links carry `cloudshell_git_branch=main`.
- Never published: `*.tfvars` (except `*.tfvars.example`), `*.tfstate*`, `.terraform/`, `backend.tf`, `*.pem`, `*.key`, `.env`, anything under `internal/`.
- Terraform state keys (`prefix` in `backend.tf.example`, `remote_state_prefix`) never change.
- The live app stays on release `fbe01ae`; `pnpm release` is paused for all of part 1.
- All repositories stay under `IamABS3C`. Commit subjects are imperative, one sentence, no co-author footer.
- This local Claude Code session cannot write to this repository's `.git` from its sandbox: run git and Docker steps with the user's permission, or inside the dev container once Task 2 exists.

## Review Focus

- A `template.yml` whose `id` differs from its folder name, or whose cloud/role disagrees with the id → validation must fail and name the folder (Task 3 test `test_id_must_equal_folder`).
- A parameter required in `main.bicep` / `template.yaml` / `variables.tf` but missing from `template.yml`, or present in `template.yml` but missing from the portal form's outputs → parameter check fails naming template, format and parameter (Task 4 tests `test_missing_in_contract`, `test_portal_form_missing_required_output`).
- A generated file edited by hand → `generate --check` fails naming the file (Task 5 test `test_check_reports_hand_edit_without_az`).
- A description containing `|`, `<` or a newline → the README parameter table stays one row per parameter (Task 5 test `test_readme_escapes_table_cells`).
- A real `terraform.tfvars`, state file or `backend.tf` inside a template folder → publish refuses and names it (Task 7 test `test_publish_refuses_denied_files`).

---

## File structure

| Path | Responsibility |
|---|---|
| `RELEASE_PAUSED` | Reason the release is paused; its presence stops `scripts/release.sh` |
| `tools/launchpad/` | The AWS Launchpad, imported (no `dist/`, `build/`, caches) |
| `internal/launchpad-panel/` | The Launchpad's expert-panel notes (never published) |
| `.devcontainer/devcontainer.json`, `Dockerfile`, `install-tools.sh`, `doctor.sh`, `tools.lock` | The one build environment and its pinned versions |
| `tools/__init__.py`, `tools/templates/__init__.py` | Package markers |
| `tools/templates/schema/template.schema.json` | JSON Schema for `template.yml` |
| `tools/templates/model.py` | Load and validate templates (schema + cross-field rules) |
| `tools/templates/params.py` | Read parameters from each format; compare with the contract |
| `tools/templates/generate.py` | Write or check generated files |
| `tools/templates/links.py` | Mirror URLs (Deploy to Azure, Cloud Shell, raw) |
| `tools/templates/lint.py` | Run each cloud's linters per template |
| `tools/templates/guard/abstract.guard` | cfn-guard rules |
| `tools/templates/publish.py` | Assemble the mirror tree and check it |
| `tools/templates/__main__.py` | CLI: `python -m tools.templates <command>` |
| `tools/templates/tests/…` | pytest suite and fixtures |
| `pytest.ini` | Test discovery and the `tools` marker |
| `.github/workflows/templates.yml` | CI for the new layout, in the dev container |
| `docs/TEMPLATES.md` | How to add, change or remove a template |

---

### Task 1: Safeguard — tag, pause releases, import the Launchpad

**Files:**
- Create: `RELEASE_PAUSED`, `tools/launchpad/**`, `internal/launchpad-panel/**`
- Modify: `scripts/release.sh` (add the pause check after `cd`), `.gitignore`

**Interfaces:**
- Produces: tag `archive/pre-reset` on `fbe01ae`; `tools/launchpad/launchpad.py` importable with `gen_cfn(scenario: str, o: dict) -> tuple[str, str]`.

- [ ] **Step 1: Create the branch and tag the pre-reset state**

```bash
cd $HOME/Documents/GitHub/abstract-cloud-onboarding
git checkout main && git pull --ff-only
git tag archive/pre-reset fbe01ae
git push origin archive/pre-reset
git checkout -b part1a/foundation
```

Expected: `git ls-remote --tags origin archive/pre-reset` prints `fbe01ae…`.

- [ ] **Step 2: Write the failing release-pause check**

Run: `printf 'Paused for the part 1 migration; the live app stays on fbe01ae.\n' > RELEASE_PAUSED && bash scripts/release.sh; echo "exit=$?"`
Expected (before the change): the script proceeds past "What is being released" (or stops on a different reason) — it does not mention the pause.

- [ ] **Step 3: Add the pause check to `scripts/release.sh`**

Insert directly after the `cd "$(git rev-parse --show-toplevel)"` line:

```bash
if [ -f RELEASE_PAUSED ]; then
  printf '\n  RELEASE STOPPED: %s\n  Remove RELEASE_PAUSED through a PR to release again.\n\n' "$(cat RELEASE_PAUSED)" >&2
  exit 1
fi
```

- [ ] **Step 4: Verify the pause works**

Run: `bash scripts/release.sh; echo "exit=$?"`
Expected: `RELEASE STOPPED: Paused for the part 1 migration; the live app stays on fbe01ae.` and `exit=1`.

- [ ] **Step 5: Import the Launchpad without build output**

```bash
SRC=$HOME/Documents/GitHub/abstract-cs-nexus/report-output/abstract-aws-launchpad
rsync -a --exclude dist --exclude build --exclude __pycache__ --exclude panel \
  --exclude '*.pyc' --exclude .DS_Store "$SRC/" tools/launchpad/
rsync -a "$SRC/panel/" internal/launchpad-panel/
du -sh tools/launchpad internal/launchpad-panel
```

Expected: `tools/launchpad` under 3 MB; `launchpad.py`, `data/`, `static/`, `templates_tf/`, `bin/` present.

- [ ] **Step 6: Prove the imported Launchpad still generates CloudFormation**

Run:
```bash
python3 -c "import sys; sys.path.insert(0,'tools/launchpad'); import launchpad as L; n,y=L.gen_cfn('kinesis',{'stream':'abstract-stream'}); print(n); assert 'AWSTemplateFormatVersion' in y"
```
Expected: a `.yaml` file name printed, no assertion error.

- [ ] **Step 7: Scan the import for secrets and real identifiers**

Run:
```bash
grep -rIlE 'AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|"private_key"|xox[bp]-|ghp_[A-Za-z0-9]{30}' tools/launchpad internal/launchpad-panel || echo "no secrets"
find tools/launchpad -name '*.tfvars' -o -name '*.tfstate*' -o -name '.env' | grep . && echo "DENIED FILES" || echo "no denied files"
```
Expected: `no secrets` and `no denied files`. If either prints a path, remove that file from the import and record why in the commit message.

- [ ] **Step 8: Commit**

```bash
git add RELEASE_PAUSED scripts/release.sh tools/launchpad internal/launchpad-panel
git commit -m "Pause releases for the migration and bring the AWS Launchpad under version control"
```

---

### Task 2: The dev container

**Files:**
- Create: `.devcontainer/devcontainer.json`, `.devcontainer/Dockerfile`, `.devcontainer/install-tools.sh`, `.devcontainer/doctor.sh`, `.devcontainer/tools.lock`
- Modify: `requirements.txt`

**Interfaces:**
- Produces: image tag `abstract-cloud-onboarding-dev:local`; `bash .devcontainer/doctor.sh [--check .devcontainer/tools.lock]` prints `name version` lines and exits 1 on a missing tool or a version differing from the lock.

- [ ] **Step 1: Add the Python dependencies**

`requirements.txt`:
```
pyyaml>=6.0
jsonschema>=4.0
python-hcl2>=7,<8
pytest>=8,<9
cfn-lint>=1,<2
```

- [ ] **Step 2: Write `.devcontainer/install-tools.sh`** (also usable as a Claude cloud environment setup script)

```bash
#!/usr/bin/env bash
# Install every tool the templates are built and checked with, at pinned versions.
# Used by the Dockerfile and, unchanged, as the setup script of non-container environments.
set -euo pipefail
TERRAFORM_VERSION=1.15.8
TFLINT_VERSION=0.64.0
BICEP_VERSION=v0.47.16
ARMTTK_REF=master
arch=$(dpkg --print-architecture)            # amd64 | arm64

apt-get update -qq
apt-get install -y -qq --no-install-recommends curl unzip git jq shellcheck ca-certificates gnupg lsb-release

# Terraform
curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_linux_${arch}.zip" -o /tmp/tf.zip
unzip -o -q /tmp/tf.zip -d /usr/local/bin && rm /tmp/tf.zip

# TFLint
curl -fsSL "https://github.com/terraform-linters/tflint/releases/download/v${TFLINT_VERSION}/tflint_linux_${arch}.zip" -o /tmp/tflint.zip
unzip -o -q /tmp/tflint.zip -d /usr/local/bin && rm /tmp/tflint.zip

# Azure CLI + pinned Bicep
curl -fsSL https://aka.ms/InstallAzureCLIDeb | bash
az bicep install --version "${BICEP_VERSION}"

# PowerShell + ARM-TTK
curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v7.6.2/powershell-7.6.2-linux-$( [ "$arch" = amd64 ] && echo x64 || echo arm64 ).tar.gz" -o /tmp/pwsh.tgz
mkdir -p /opt/powershell && tar -xzf /tmp/pwsh.tgz -C /opt/powershell && ln -sf /opt/powershell/pwsh /usr/local/bin/pwsh && rm /tmp/pwsh.tgz
git clone --depth 1 --branch "${ARMTTK_REF}" https://github.com/Azure/arm-ttk /opt/arm-ttk

# AWS CLI v2
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-$( [ "$arch" = amd64 ] && echo x86_64 || echo aarch64 ).zip" -o /tmp/aws.zip
unzip -q /tmp/aws.zip -d /tmp && /tmp/aws/install --update && rm -rf /tmp/aws /tmp/aws.zip

# cfn-guard 3
curl --proto '=https' --tlsv1.2 -sSf https://raw.githubusercontent.com/aws-cloudformation/cloudformation-guard/main/install-guard.sh | sh
cp "$HOME/.guard/bin/cfn-guard" /usr/local/bin/cfn-guard

# Google Cloud CLI
curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" > /etc/apt/sources.list.d/google-cloud-sdk.list
apt-get update -qq && apt-get install -y -qq google-cloud-cli

# Node 22 + pnpm 11.6.0
curl -fsSL https://deb.nodesource.com/setup_22.x | bash - && apt-get install -y -qq nodejs
npm install -g pnpm@11.6.0

rm -rf /var/lib/apt/lists/*
```

- [ ] **Step 3: Write `.devcontainer/Dockerfile`**

The build context is the repository root, so both files are reachable:

```dockerfile
FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm
COPY .devcontainer/install-tools.sh /tmp/install-tools.sh
RUN bash /tmp/install-tools.sh && rm /tmp/install-tools.sh
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
```

- [ ] **Step 4: Write `.devcontainer/devcontainer.json`**

```json
{
  "name": "abstract-cloud-onboarding",
  "build": { "dockerfile": "Dockerfile", "context": ".." },
  "remoteUser": "root",
  "postCreateCommand": "pnpm install --frozen-lockfile && bash .devcontainer/doctor.sh --check .devcontainer/tools.lock",
  "containerEnv": { "REQUIRE_TOOLS": "1" },
  "customizations": {
    "vscode": { "extensions": ["ms-azuretools.vscode-bicep", "hashicorp.terraform", "redhat.vscode-yaml", "timonwong.shellcheck"] }
  }
}
```

`remoteUser` is `root` because `az bicep install` and the cfn-guard installer put their binaries under the installing user's home; running as the user that installed them is what makes `az bicep` and `cfn-guard` resolve in every environment, CI included.

- [ ] **Step 5: Write `.devcontainer/doctor.sh`**

```bash
#!/usr/bin/env bash
# Print every tool and its version; with --check LOCK, exit 1 if any is missing or differs.
set -uo pipefail
v() { "$@" 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -1; }
declare -a rows=(
  "terraform $(v terraform version)"
  "tflint $(v tflint --version)"
  "bicep $(v az bicep version)"
  "az $(az version --query '"azure-cli"' -o tsv 2>/dev/null)"
  "pwsh $(v pwsh --version)"
  "arm-ttk $(git -C /opt/arm-ttk rev-parse --short HEAD 2>/dev/null)"
  "aws $(v aws --version)"
  "cfn-lint $(v cfn-lint --version)"
  "cfn-guard $(v cfn-guard --version)"
  "gcloud $(v gcloud version)"
  "shellcheck $(shellcheck --version 2>/dev/null | sed -n 's/^version: //p')"
  "node $(v node --version)"
  "pnpm $(v pnpm --version)"
  "python $(v python3 --version)"
)
out=$(printf '%s\n' "${rows[@]}")
echo "$out"
missing=$(echo "$out" | awk 'NF<2 {print $1}')
[ -z "$missing" ] || { echo "MISSING: $missing" >&2; exit 1; }
if [ "${1:-}" = "--check" ]; then
  diff <(echo "$out") "$2" >&2 || { echo "tool versions differ from $2" >&2; exit 1; }
fi
```

- [ ] **Step 6: Build the image (needs the user's permission: Docker is outside the session sandbox)**

Run: `docker build -f .devcontainer/Dockerfile -t abstract-cloud-onboarding-dev:local .`
Expected: build completes.

- [ ] **Step 7: Record the lock and prove `doctor --check` fails on drift**

```bash
docker run --rm -v "$PWD":/w -w /w abstract-cloud-onboarding-dev:local bash .devcontainer/doctor.sh > .devcontainer/tools.lock
cat .devcontainer/tools.lock
sed 's/^terraform .*/terraform 0.0.0/' .devcontainer/tools.lock > /tmp/drift.lock
docker run --rm -v "$PWD":/w -v /tmp/drift.lock:/tmp/drift.lock -w /w abstract-cloud-onboarding-dev:local bash .devcontainer/doctor.sh --check /tmp/drift.lock; echo "exit=$?"
docker run --rm -v "$PWD":/w -w /w abstract-cloud-onboarding-dev:local bash .devcontainer/doctor.sh --check .devcontainer/tools.lock; echo "exit=$?"
```
Expected: `tools.lock` has 14 lines, each `name version` with a non-empty version; the drift run exits 1 with `tool versions differ`; the real run exits 0.

- [ ] **Step 8: Commit**

```bash
git add .devcontainer requirements.txt
git commit -m "Add the one dev container every build and check runs in, with pinned tool versions"
```

From here on, run every step inside the container:
`docker run --rm -it -v "$PWD":/w -w /w -e REQUIRE_TOOLS=1 abstract-cloud-onboarding-dev:local bash`
(or open the repository in DevPod / Codespaces / a Claude cloud environment).

---

### Task 3: The `template.yml` contract and loader

**Files:**
- Create: `tools/__init__.py` (empty), `tools/templates/__init__.py` (empty), `tools/templates/schema/template.schema.json`, `tools/templates/model.py`, `pytest.ini`, `tools/templates/tests/__init__.py` (empty), `tools/templates/tests/conftest.py`, `tools/templates/tests/test_model.py`, fixtures under `tools/templates/tests/fixtures/templates/`

**Interfaces:**
- Produces:
  - `@dataclass Parameter(name: str, type: str, required: bool, description: str, example: object | None, default: object | None, find_it: str | None, secret: bool)`
  - `@dataclass Template(path: Path, id: str, cloud: str, role: str, title: str, formats: list[str], parameters: list[Parameter], outputs: list[str], raw: dict)`
  - `load_template(folder: Path) -> Template` — raises `ContractError(list[str])`
  - `load_all(root: Path) -> list[Template]` — every `<root>/<cloud>/<id>/template.yml`; raises `ContractError` with every problem across all templates
  - `AUTHORED_FILES: dict[str, dict[str, list[str]]]` — cloud → format → files that must exist
  - `class ContractError(Exception): problems: list[str]`

- [ ] **Step 1: Write the schema `tools/templates/schema/template.schema.json`**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "additionalProperties": false,
  "required": ["id", "title", "cloud", "role", "scope", "summary", "formats", "permissions",
               "creates", "never_touches", "parameters", "outputs", "live_test"],
  "properties": {
    "id": {"type": "string",
           "pattern": "^(azure|aws|gcp)-(foundation|source|access|destination|monitoring|archive)-[a-z0-9]+(-[a-z0-9]+)*$"},
    "title": {"type": "string", "minLength": 3},
    "cloud": {"enum": ["azure", "aws", "gcp"]},
    "role": {"enum": ["foundation", "source", "access", "destination", "monitoring", "archive"]},
    "scope": {"enum": ["tenant", "management-group", "subscription", "resource-group",
                       "organization", "account", "region", "folder", "project"]},
    "summary": {"type": "string", "minLength": 10},
    "formats": {"type": "array", "minItems": 1, "uniqueItems": true,
                "items": {"enum": ["bicep", "arm", "portal-ui", "script", "terraform",
                                   "cloudformation", "launch-stack", "cloud-shell"]}},
    "depends_on": {"type": "array", "items": {"type": "string"}},
    "permissions": {"type": "array", "items": {
      "type": "object", "additionalProperties": false, "required": ["role", "where", "why"],
      "properties": {"role": {"type": "string"}, "where": {"type": "string"}, "why": {"type": "string"}}}},
    "creates": {"type": "array", "items": {"type": "string"}},
    "never_touches": {"type": "array", "items": {"type": "string"}},
    "parameters": {"type": "array", "items": {
      "type": "object", "additionalProperties": false,
      "required": ["name", "type", "required", "description"],
      "properties": {
        "name": {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_]*$"},
        "type": {"enum": ["string", "int", "bool", "array", "object", "securestring"]},
        "required": {"type": "boolean"},
        "description": {"type": "string", "minLength": 3},
        "example": {}, "default": {},
        "find_it": {"type": "string"},
        "secret": {"type": "boolean"},
        "allowed": {"type": "array"}}}},
    "outputs": {"type": "array", "items": {"type": "string"}},
    "abstract": {"type": "object", "additionalProperties": false, "required": ["integration"],
      "properties": {
        "integration": {"type": "string", "pattern": "^[a-z0-9_]+$"},
        "parameters_from_outputs": {"type": "object",
          "additionalProperties": {"type": "string", "pattern": "^outputs\\.[A-Za-z0-9_]+$"}},
        "parser": {"type": ["string", "null"]}}},
    "verify": {"type": "array", "items": {"type": "string"}},
    "live_test": {"enum": ["canary", "static"]},
    "lint_skip": {"type": "array", "items": {
      "type": "object", "additionalProperties": false, "required": ["check", "reason"],
      "properties": {"check": {"type": "string"}, "reason": {"type": "string", "minLength": 10}}}}
  }
}
```

- [ ] **Step 2: Create the fixtures** (minimal valid templates, one per cloud)

`tools/templates/tests/fixtures/templates/azure/azure-source-fixture-hub/template.yml`:
```yaml
id: azure-source-fixture-hub
title: Fixture hub source
cloud: azure
role: source
scope: resource-group
summary: A minimal Azure template used only by the tooling tests.
formats: [bicep, arm, portal-ui, script]
permissions: [{role: Contributor, where: resource group, why: create the fixture}]
creates: [Nothing real]
never_touches: [everything]
parameters:
  - {name: eventHubName, type: string, required: true, description: "Event Hub name", example: abstract-logs}
  - {name: location, type: string, required: false, description: "Region", default: "[resourceGroup().location]"}
outputs: [hubName]
live_test: static
```

`…/azure-source-fixture-hub/main.bicep`:
```bicep
@description('Event Hub name')
param eventHubName string
param location string = resourceGroup().location
output hubName string = eventHubName
output where string = location
```

`…/azure-source-fixture-hub/createUiDefinition.json`:
```json
{
  "$schema": "https://schema.management.azure.com/schemas/0.1.2-preview/CreateUIDefinition.MultiVm.json#",
  "handler": "Microsoft.Azure.CreateUIDef",
  "version": "0.1.2-preview",
  "parameters": {
    "basics": [{"name": "eventHubName", "type": "Microsoft.Common.TextBox", "label": "Event Hub name",
                "constraints": {"required": true}}],
    "steps": [],
    "outputs": {"eventHubName": "[basics('eventHubName')]", "location": "[location()]"}
  }
}
```

`…/azure-source-fixture-hub/deploy.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
az deployment group create --resource-group "${1:?resource group}" \
  --template-file azuredeploy.json --parameters @parameters.example.json
```

`…/azure-source-fixture-hub/azuredeploy.json` — the precompiled ARM used by tests that run without `az`:
```json
{
  "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
  "contentVersion": "1.0.0.0",
  "parameters": {
    "eventHubName": {"type": "string", "metadata": {"description": "Event Hub name"}},
    "location": {"type": "string", "defaultValue": "[resourceGroup().location]"}
  },
  "resources": [],
  "outputs": {
    "hubName": {"type": "string", "value": "[parameters('eventHubName')]"},
    "where": {"type": "string", "value": "[parameters('location')]"}
  }
}
```

`tools/templates/tests/fixtures/templates/aws/aws-source-fixture-bucket/template.yml`:
```yaml
id: aws-source-fixture-bucket
title: Fixture bucket source
cloud: aws
role: source
scope: account
summary: A minimal AWS template used only by the tooling tests.
formats: [cloudformation, script]
permissions: [{role: CloudFormation full access, where: account, why: create the fixture}]
creates: [Nothing real]
never_touches: [everything]
parameters:
  - {name: BucketName, type: string, required: true, description: "Bucket name", example: acme-security-logs}
  - {name: NamePrefix, type: string, required: false, description: "Name prefix", default: abstract}
outputs: [QueueArn]
live_test: static
```

`…/aws-source-fixture-bucket/template.yaml`:
```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: Fixture used only by the tooling tests.
Parameters:
  BucketName:
    Type: String
    Description: Bucket name
  NamePrefix:
    Type: String
    Default: abstract
    Description: Name prefix
Resources:
  Queue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: !Sub "${NamePrefix}-${BucketName}"
      SqsManagedSseEnabled: true
Outputs:
  QueueArn:
    Value: !GetAtt Queue.Arn
```

`…/aws-source-fixture-bucket/deploy.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
aws cloudformation deploy --stack-name "${1:?stack name}" --template-file template.yaml \
  --parameter-overrides "$(jq -r '.[] | "\(.ParameterKey)=\(.ParameterValue)"' parameters.example.json)"
```

`tools/templates/tests/fixtures/templates/gcp/gcp-source-fixture-topic/template.yml`:
```yaml
id: gcp-source-fixture-topic
title: Fixture topic source
cloud: gcp
role: source
scope: project
summary: A minimal Google Cloud template used only by the tooling tests.
formats: [terraform, script, cloud-shell]
permissions: [{role: Pub/Sub Admin, where: project, why: create the fixture}]
creates: [Nothing real]
never_touches: [everything]
parameters:
  - {name: project_id, type: string, required: true, description: "Project id", example: acme-logging}
  - {name: topic_name, type: string, required: false, description: "Topic name", default: abstract-logs}
outputs: [topic_id]
live_test: static
```

`…/gcp-source-fixture-topic/variables.tf`:
```hcl
variable "project_id" {
  type        = string
  description = "Project id"
}
variable "topic_name" {
  type        = string
  default     = "abstract-logs"
  description = "Topic name"
}
```

`…/gcp-source-fixture-topic/main.tf`:
```hcl
terraform {
  required_version = ">= 1.5"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
}
resource "google_pubsub_topic" "this" {
  project = var.project_id
  name    = var.topic_name
}
output "topic_id" { value = google_pubsub_topic.this.id }
```

`…/gcp-source-fixture-topic/deploy.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
terraform init -input=false
terraform apply -input=false -var-file=terraform.tfvars
```

`…/gcp-source-fixture-topic/TUTORIAL.md`:
```markdown
# Fixture topic source

## Sign in first

Run `gcloud auth login`.
```

Also create `tools/templates/tests/fixtures/templates/azure/old-layout-folder/README.md` with the text `Old layout, no template.yml.` (proves old folders are ignored).

- [ ] **Step 3: Write `pytest.ini` and `conftest.py`**

`pytest.ini`:
```ini
[pytest]
testpaths = tools/templates/tests
markers =
    tools: needs an external CLI (az, cfn-lint, terraform...); skipped locally when missing, required in CI (REQUIRE_TOOLS=1)
```

`tools/templates/tests/conftest.py`:
```python
import os
import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A fresh copy of the fixture templates, safe to edit in a test."""
    dest = tmp_path / "templates"
    shutil.copytree(FIXTURES, dest)
    return dest


def need(*tools: str) -> None:
    """Skip when a CLI is missing, unless CI demands every tool (REQUIRE_TOOLS=1)."""
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(f"required tool(s) missing: {', '.join(missing)}")
        pytest.skip(f"missing tool(s): {', '.join(missing)}")
```

- [ ] **Step 4: Write the failing tests `tools/templates/tests/test_model.py`**

```python
from pathlib import Path

import pytest
import yaml

from tools.templates.model import ContractError, load_all, load_template


def edit(folder: Path, **changes) -> None:
    p = folder / "template.yml"
    data = yaml.safe_load(p.read_text())
    data.update(changes)
    p.write_text(yaml.safe_dump(data, sort_keys=False))


def test_loads_all_three_fixtures_and_ignores_old_layout(tree):
    ids = sorted(t.id for t in load_all(tree))
    assert ids == ["aws-source-fixture-bucket", "azure-source-fixture-hub", "gcp-source-fixture-topic"]


def test_parameters_are_typed(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    p = {x.name: x for x in t.parameters}
    assert p["eventHubName"].required is True and p["location"].required is False
    assert p["eventHubName"].example == "abstract-logs"


def test_id_must_equal_folder(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", id="azure-source-other-name")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("azure-source-fixture-hub" in p and "folder" in p for p in e.value.problems)


def test_cloud_and_role_must_match_id(tree):
    edit(tree / "aws" / "aws-source-fixture-bucket", role="access")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("role" in p and "aws-source-fixture-bucket" in p for p in e.value.problems)


def test_schema_violation_is_reported(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", role="sink")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("gcp-source-fixture-topic" in p for p in e.value.problems)


def test_title_has_at_most_six_words(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", title="One two three four five six seven")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("six words" in p for p in e.value.problems)


def test_format_must_belong_to_cloud(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic", formats=["terraform", "portal-ui"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("portal-ui" in p for p in e.value.problems)


def test_authored_file_must_exist(tree):
    (tree / "aws" / "aws-source-fixture-bucket" / "deploy.sh").unlink()
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("deploy.sh" in p for p in e.value.problems)


def test_depends_on_must_exist(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", depends_on=["azure-foundation-missing"])
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("azure-foundation-missing" in p for p in e.value.problems)


def test_output_mapping_must_name_a_declared_output(tree):
    edit(tree / "gcp" / "gcp-source-fixture-topic",
         abstract={"integration": "google_cloud_pub_sub", "parameters_from_outputs": {"subscription_id": "outputs.nope"}})
    with pytest.raises(ContractError) as e:
        load_all(tree)
    assert any("outputs.nope" in p for p in e.value.problems)


def test_all_problems_reported_together(tree):
    edit(tree / "azure" / "azure-source-fixture-hub", id="azure-source-wrong")
    edit(tree / "gcp" / "gcp-source-fixture-topic", role="sink")
    with pytest.raises(ContractError) as e:
        load_all(tree)
    joined = "\n".join(e.value.problems)
    assert "azure-source-fixture-hub" in joined and "gcp-source-fixture-topic" in joined
```

- [ ] **Step 5: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_model.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'tools.templates.model'`.

- [ ] **Step 6: Write `tools/templates/model.py`**

```python
"""Load and validate templates: one folder per template, recognised by its template.yml."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema
import yaml

SCHEMA = json.loads((Path(__file__).parent / "schema" / "template.schema.json").read_text())

FORMATS_BY_CLOUD = {
    "azure": {"bicep", "arm", "portal-ui", "script", "terraform"},
    "aws": {"cloudformation", "launch-stack", "script", "terraform"},
    "gcp": {"terraform", "script", "cloud-shell"},
}

# Files a person writes. Generated files (azuredeploy.json, parameter examples, README.md)
# are checked by generate.py, not here.
AUTHORED_FILES = {
    "azure": {"bicep": ["main.bicep"], "portal-ui": ["createUiDefinition.json"],
              "script": ["deploy.sh"], "terraform": ["terraform/main.tf", "terraform/variables.tf"]},
    "aws": {"cloudformation": ["template.yaml"], "script": ["deploy.sh"],
            "terraform": ["terraform/main.tf", "terraform/variables.tf"]},
    "gcp": {"terraform": ["main.tf", "variables.tf"], "script": ["deploy.sh"], "cloud-shell": ["TUTORIAL.md"]},
}


class ContractError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Parameter:
    name: str
    type: str
    required: bool
    description: str
    example: object | None = None
    default: object | None = None
    find_it: str | None = None
    secret: bool = False


@dataclass
class Template:
    path: Path
    id: str
    cloud: str
    role: str
    title: str
    formats: list[str]
    parameters: list[Parameter]
    outputs: list[str]
    raw: dict = field(repr=False)


def _problems(folder: Path, data: object) -> list[str]:
    where = f"{folder.parent.name}/{folder.name}"
    if not isinstance(data, dict):
        return [f"{where}: template.yml is not a mapping"]
    out = [f"{where}: {'/'.join(map(str, e.path)) or '(root)'}: {e.message}"
           for e in sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.path))]
    if out:
        return out
    if data["id"] != folder.name:
        out.append(f"{where}: id {data['id']!r} must equal the folder name {folder.name!r}")
    cloud, role = data["id"].split("-")[0], data["id"].split("-")[1]
    if data["cloud"] != folder.parent.name or cloud != data["cloud"]:
        out.append(f"{where}: cloud {data['cloud']!r} must match the id and the parent folder {folder.parent.name!r}")
    if role != data["role"]:
        out.append(f"{where}: role {data['role']!r} must match the role in the id ({role!r})")
    if len(data["title"].split()) > 6:
        out.append(f"{where}: title must be six words at most: {data['title']!r}")
    for f in data["formats"]:
        if f not in FORMATS_BY_CLOUD[data["cloud"]]:
            out.append(f"{where}: format {f!r} is not a {data['cloud']} format")
        for rel in AUTHORED_FILES[data["cloud"]].get(f, []):
            if not (folder / rel).is_file():
                out.append(f"{where}: format {f!r} needs {rel}")
    if "launch-stack" in data["formats"] and "cloudformation" not in data["formats"]:
        out.append(f"{where}: launch-stack needs the cloudformation format")
    outputs = set(data["outputs"])
    for key, ref in (data.get("abstract") or {}).get("parameters_from_outputs", {}).items():
        if ref.split(".", 1)[1] not in outputs:
            out.append(f"{where}: abstract.parameters_from_outputs.{key} refers to {ref}, which is not in outputs")
    names = [p["name"] for p in data["parameters"]]
    for dup in {n for n in names if names.count(n) > 1}:
        out.append(f"{where}: parameter {dup!r} is declared twice")
    return out


def _build(folder: Path, data: dict) -> Template:
    params = [Parameter(name=p["name"], type=p["type"], required=p["required"], description=p["description"],
                        example=p.get("example"), default=p.get("default"), find_it=p.get("find_it"),
                        secret=p.get("secret", False)) for p in data["parameters"]]
    return Template(path=folder, id=data["id"], cloud=data["cloud"], role=data["role"], title=data["title"],
                    formats=list(data["formats"]), parameters=params, outputs=list(data["outputs"]), raw=data)


def load_template(folder: Path) -> Template:
    data = yaml.safe_load((folder / "template.yml").read_text(encoding="utf-8"))
    problems = _problems(folder, data)
    if problems:
        raise ContractError(problems)
    return _build(folder, data)


def load_all(root: Path) -> list[Template]:
    templates, problems = [], []
    for yml in sorted(root.glob("*/*/template.yml")):
        try:
            templates.append(load_template(yml.parent))
        except ContractError as e:
            problems.extend(e.problems)
        except yaml.YAMLError as e:
            problems.append(f"{yml.parent.parent.name}/{yml.parent.name}: template.yml is not valid YAML: {e}")
    ids = {t.id for t in templates}
    for t in templates:
        for dep in t.raw.get("depends_on", []):
            if dep not in ids:
                problems.append(f"{t.cloud}/{t.id}: depends_on {dep!r}, which is not a template")
    if problems:
        raise ContractError(problems)
    return templates
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python -m pytest tools/templates/tests/test_model.py -q`
Expected: `11 passed`.

- [ ] **Step 8: Commit**

```bash
git add tools pytest.ini
git commit -m "Define the template.yml contract and load every template against it"
```

---

### Task 4: Parameter consistency across formats

**Files:**
- Create: `tools/templates/params.py`, `tools/templates/tests/test_params.py`

**Interfaces:**
- Consumes: `Template`, `Parameter`, `load_template` (Task 3); fixtures (Task 3).
- Produces:
  - `@dataclass SourceParam(name: str, type: str, required: bool)`
  - `from_arm(arm_json: dict) -> dict[str, SourceParam]`
  - `from_cfn(path: Path) -> dict[str, SourceParam]`
  - `from_tf(folder: Path) -> dict[str, SourceParam]`
  - `portal_outputs(path: Path) -> set[str]`
  - `compile_bicep(path: Path) -> dict` (runs `az bicep build --stdout`)
  - `check(t: Template, arm: dict | None = None) -> list[str]` — every disagreement; `arm` lets callers pass compiled ARM.

- [ ] **Step 1: Write the failing tests `tools/templates/tests/test_params.py`**

```python
import json
from pathlib import Path

import yaml

from tools.templates import params
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def arm_of(folder: Path) -> dict:
    return json.loads((folder / "azuredeploy.json").read_text())


def test_fixtures_agree(tree):
    for cloud, tid in [("azure", "azure-source-fixture-hub"), ("aws", "aws-source-fixture-bucket"),
                       ("gcp", "gcp-source-fixture-topic")]:
        t = load_template(tree / cloud / tid)
        arm = arm_of(t.path) if cloud == "azure" else None
        assert params.check(t, arm=arm) == [], tid


def test_readers():
    assert params.from_arm({"parameters": {"a": {"type": "SecureString"}, "b": {"type": "int", "defaultValue": 1}}}) == {
        "a": params.SourceParam("a", "securestring", True), "b": params.SourceParam("b", "int", False)}


def test_missing_in_contract(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    cfn = folder / "template.yaml"
    cfn.write_text(cfn.read_text().replace("Parameters:\n", "Parameters:\n  QueueName:\n    Type: String\n", 1))
    problems = params.check(load_template(folder))
    assert any("QueueName" in p and "template.yaml" in p and "not declared" in p for p in problems)


def test_missing_in_source(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "region", "type": "string", "required": True, "description": "Region"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    problems = params.check(load_template(folder))
    assert any("region" in p and "variables.tf" in p for p in problems)


def test_required_mismatch(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    tf = folder / "variables.tf"
    tf.write_text(tf.read_text().replace('  default     = "abstract-logs"\n', ""))
    problems = params.check(load_template(folder))
    assert any("topic_name" in p and "required" in p for p in problems)


def test_type_mismatch(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    arm = arm_of(folder)
    arm["parameters"]["eventHubName"]["type"] = "int"
    problems = params.check(load_template(folder), arm=arm)
    assert any("eventHubName" in p and "type" in p for p in problems)


def test_portal_form_missing_required_output(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    ui = folder / "createUiDefinition.json"
    data = json.loads(ui.read_text())
    del data["parameters"]["outputs"]["eventHubName"]
    ui.write_text(json.dumps(data))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("eventHubName" in p and "createUiDefinition.json" in p for p in problems)


def test_portal_form_names_unknown_parameter(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    ui = folder / "createUiDefinition.json"
    data = json.loads(ui.read_text())
    data["parameters"]["outputs"]["ghost"] = "[basics('ghost')]"
    ui.write_text(json.dumps(data))
    problems = params.check(load_template(folder), arm=arm_of(folder))
    assert any("ghost" in p for p in problems)


def test_deploy_script_must_use_the_parameters_file(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    (folder / "deploy.sh").write_text("#!/usr/bin/env bash\naws cloudformation deploy --stack-name x --template-file template.yaml\n")
    problems = params.check(load_template(folder))
    assert any("deploy.sh" in p and "parameters.example.json" in p for p in problems)


def test_compiled_bicep_matches_contract(tree):
    need("az")
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    assert params.check(t) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_params.py -q`
Expected: FAIL — `ImportError: cannot import name 'params'`.

- [ ] **Step 3: Write `tools/templates/params.py`**

```python
"""Read each format's parameters and compare them with the template.yml contract."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import hcl2
import yaml

from .model import Template


@dataclass(frozen=True)
class SourceParam:
    name: str
    type: str
    required: bool


_ARM = {"string": "string", "securestring": "securestring", "int": "int", "bool": "bool",
        "array": "array", "object": "object", "secureobject": "object"}


def from_arm(arm: dict) -> dict[str, SourceParam]:
    return {n: SourceParam(n, _ARM.get(str(p.get("type", "")).lower(), str(p.get("type", "")).lower()),
                           "defaultValue" not in p)
            for n, p in (arm.get("parameters") or {}).items()}


class _CfnLoader(yaml.SafeLoader):
    """Accept CloudFormation short-form tags (!Ref, !Sub, ...) without interpreting them."""


_CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _cfn_type(t: str) -> str:
    if t == "Number":
        return "int"
    if t.startswith("List<") or t == "CommaDelimitedList":
        return "array"
    return "string"


def from_cfn(path: Path) -> dict[str, SourceParam]:
    doc = yaml.load(path.read_text(encoding="utf-8"), Loader=_CfnLoader) or {}
    out = {}
    for n, p in (doc.get("Parameters") or {}).items():
        t = "securestring" if p.get("NoEcho") in (True, "true", "True") else _cfn_type(str(p.get("Type", "String")))
        out[n] = SourceParam(n, t, "Default" not in p)
    return out


def _tf_type(t: object) -> str:
    s = str(t or "string").replace("${", "").replace("}", "").strip()
    if s.startswith(("list", "set", "tuple")):
        return "array"
    if s.startswith(("map", "object")):
        return "object"
    return {"string": "string", "number": "int", "bool": "bool"}.get(s, "string")


def from_tf(folder: Path) -> dict[str, SourceParam]:
    out = {}
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            doc = hcl2.load(fh)
        for block in doc.get("variable", []):
            for name, body in block.items():
                t = "securestring" if body.get("sensitive") is True else _tf_type(body.get("type"))
                out[name] = SourceParam(name, t, "default" not in body)
    return out


def portal_outputs(path: Path) -> set[str]:
    return set(json.loads(path.read_text(encoding="utf-8"))["parameters"]["outputs"])


def compile_bicep(path: Path) -> dict:
    r = subprocess.run(["az", "bicep", "build", "--file", str(path), "--stdout"],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def _compare(t: Template, source: dict[str, SourceParam], label: str) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    declared = {p.name: p for p in t.parameters}
    out = []
    for n in sorted(set(source) - set(declared)):
        out.append(f"{where}: parameter {n!r} is in {label} but not declared in template.yml")
    for n in sorted(set(declared) - set(source)):
        out.append(f"{where}: parameter {n!r} is declared in template.yml but missing from {label}")
    for n in sorted(set(declared) & set(source)):
        d, s = declared[n], source[n]
        if d.required != s.required:
            out.append(f"{where}: parameter {n!r} is {'required' if d.required else 'optional'} in template.yml "
                       f"but {'required' if s.required else 'optional'} in {label}")
        if d.type != s.type:
            out.append(f"{where}: parameter {n!r} has type {d.type!r} in template.yml but {s.type!r} in {label}")
    return out


def check(t: Template, arm: dict | None = None) -> list[str]:
    where = f"{t.cloud}/{t.id}"
    out: list[str] = []
    if t.cloud == "azure":
        if "bicep" in t.formats:
            compiled = arm if arm is not None else compile_bicep(t.path / "main.bicep")
            out += _compare(t, from_arm(compiled), "main.bicep")
        if "portal-ui" in t.formats:
            ui = portal_outputs(t.path / "createUiDefinition.json")
            names = {p.name for p in t.parameters}
            for p in t.parameters:
                if p.required and p.name not in ui:
                    out.append(f"{where}: required parameter {p.name!r} is not an output of createUiDefinition.json")
            for n in sorted(ui - names):
                out.append(f"{where}: createUiDefinition.json outputs {n!r}, which is not a parameter")
    if t.cloud == "aws" and "cloudformation" in t.formats:
        out += _compare(t, from_cfn(t.path / "template.yaml"), "template.yaml")
    if t.cloud == "gcp" and "terraform" in t.formats:
        out += _compare(t, from_tf(t.path), "variables.tf")
    if "terraform" in t.formats and t.cloud != "gcp":
        out += _compare(t, from_tf(t.path / "terraform"), "terraform/variables.tf")
    if "script" in t.formats:
        expected = "terraform.tfvars" if t.cloud == "gcp" else "parameters.example.json"
        if expected not in (t.path / "deploy.sh").read_text(encoding="utf-8"):
            out.append(f"{where}: deploy.sh must read {expected}")
    return out
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tools/templates/tests/test_params.py -q`
Expected: `9 passed, 1 skipped` locally without `az`; `10 passed` in the container.

- [ ] **Step 5: Commit**

```bash
git add tools/templates/params.py tools/templates/tests/test_params.py
git commit -m "Check every format's parameters against the template contract"
```

---

### Task 5: Mirror links and generated files

**Files:**
- Create: `tools/templates/links.py`, `tools/templates/generate.py`, `tools/templates/tests/test_generate.py`

**Interfaces:**
- Consumes: `Template`, `load_all`, `params.compile_bicep` (Tasks 3–4).
- Produces:
  - `links.MIRROR = "IamABS3C/abstract-cloud-templates"`, `links.BRANCH = "main"`
  - `links.raw_url(t: Template, file: str) -> str`
  - `links.deploy_to_azure(t: Template) -> str`
  - `links.cloud_shell(t: Template) -> str`
  - `generate.expected_files(t: Template) -> dict[str, str]` — relative path → content
  - `generate.run(root: Path, check: bool) -> list[str]` — stale/missing files when `check`, written files otherwise

- [ ] **Step 1: Write the failing tests `tools/templates/tests/test_generate.py`**

```python
import json
from pathlib import Path
from urllib.parse import unquote

import yaml

from tools.templates import generate, links
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def test_links_point_at_the_mirror_on_main(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    url = links.cloud_shell(t)
    assert "cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates" in url
    assert "cloudshell_git_branch=main" in url
    assert "cloudshell_workspace=templates/gcp/gcp-source-fixture-topic" in url
    az = load_template(tree / "azure" / "azure-source-fixture-hub")
    d = unquote(links.deploy_to_azure(az))
    assert "raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/azure-source-fixture-hub/azuredeploy.json" in d
    assert "createUiDefinition.json" in d


def test_aws_parameters_example_is_cli_format(tree):
    files = generate.expected_files(load_template(tree / "aws" / "aws-source-fixture-bucket"))
    assert json.loads(files["parameters.example.json"]) == [
        {"ParameterKey": "BucketName", "ParameterValue": "acme-security-logs"},
        {"ParameterKey": "NamePrefix", "ParameterValue": "abstract"}]


def test_azure_parameters_example_is_arm_format(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    files = generate.expected_files(t, arm=json.loads((t.path / "azuredeploy.json").read_text()))
    doc = json.loads(files["parameters.example.json"])
    assert doc["parameters"] == {"eventHubName": {"value": "abstract-logs"}}


def test_gcp_tfvars_example(tree):
    files = generate.expected_files(load_template(tree / "gcp" / "gcp-source-fixture-topic"))
    assert files["terraform.tfvars.example"] == 'project_id = "acme-logging"\ntopic_name = "abstract-logs"\n'


def test_readme_has_deploy_and_parameters(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    readme = generate.expected_files(t)["README.md"]
    assert readme.startswith("# Fixture topic source\n")
    assert "cloudshell_git_branch=main" in readme
    assert "| `project_id` | string | yes |" in readme


def test_readme_escapes_table_cells(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"][0]["description"] = "Bucket | name <with>\nnewline"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    readme = generate.expected_files(load_template(folder))["README.md"]
    row = [line for line in readme.splitlines() if line.startswith("| `BucketName`")]
    assert len(row) == 1 and "\\|" in row[0] and "&lt;with&gt;" in row[0]


def test_check_reports_missing_then_clean_then_hand_edit(tree):
    need("az")
    assert generate.run(tree, check=True)                     # nothing generated yet
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    readme = tree / "aws" / "aws-source-fixture-bucket" / "README.md"
    readme.write_text(readme.read_text() + "hand edit\n")
    stale = generate.run(tree, check=True)
    assert stale == ["aws/aws-source-fixture-bucket/README.md"]


def test_check_reports_hand_edit_without_az(tree, monkeypatch):
    fixture_arm = json.loads((tree / "azure" / "azure-source-fixture-hub" / "azuredeploy.json").read_text())
    monkeypatch.setattr(generate, "compile_arm", lambda t: json.dumps(fixture_arm, indent=2) + "\n")
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    p = tree / "gcp" / "gcp-source-fixture-topic" / "terraform.tfvars.example"
    p.write_text("project_id = \"edited\"\n")
    assert generate.run(tree, check=True) == ["gcp/gcp-source-fixture-topic/terraform.tfvars.example"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_generate.py -q`
Expected: FAIL — `ImportError: cannot import name 'generate'`.

- [ ] **Step 3: Write `tools/templates/links.py`**

```python
"""Every public link a template exposes points at the one mirror, on main."""
from __future__ import annotations

from urllib.parse import quote

from .model import Template

MIRROR = "IamABS3C/abstract-cloud-templates"
BRANCH = "main"


def repo_path(t: Template, file: str = "") -> str:
    return f"templates/{t.cloud}/{t.id}" + (f"/{file}" if file else "")


def raw_url(t: Template, file: str) -> str:
    return f"https://raw.githubusercontent.com/{MIRROR}/{BRANCH}/{repo_path(t, file)}"


def deploy_to_azure(t: Template) -> str:
    url = "https://portal.azure.com/#create/Microsoft.Template/uri/" + quote(raw_url(t, "azuredeploy.json"), safe="")
    if "portal-ui" in t.formats:
        url += "/createUIDefinitionUri/" + quote(raw_url(t, "createUiDefinition.json"), safe="")
    return url


def cloud_shell(t: Template) -> str:
    return ("https://shell.cloud.google.com/cloudshell/editor"
            f"?cloudshell_git_repo=https://github.com/{MIRROR}"
            f"&cloudshell_git_branch={BRANCH}"
            f"&cloudshell_workspace={repo_path(t)}"
            "&cloudshell_tutorial=TUTORIAL.md")
```

- [ ] **Step 4: Write `tools/templates/generate.py`**

```python
"""Write, or check, every generated file. Generated files are never edited by hand."""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import links
from .model import Template, load_all
from .params import compile_bicep

BANNER = "<!-- Generated from template.yml by `python -m tools.templates generate`. Do not edit. -->"


def compile_arm(t: Template) -> str:
    return json.dumps(compile_bicep(t.path / "main.bicep"), indent=2) + "\n"


def _example(p) -> object:
    if p.example is not None:
        return p.example
    if p.default is not None and not (isinstance(p.default, str) and p.default.startswith("[")):
        return p.default
    return f"<{p.name}>"


def _cell(text: str) -> str:
    return html.escape(" ".join(str(text).split()), quote=False).replace("|", "\\|")


def _tfvalue(v: object) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, dict)):
        return json.dumps(v)
    return json.dumps(str(v))


def _params_example(t: Template, arm: dict | None) -> tuple[str, str] | None:
    if t.cloud == "azure":
        keep = [p for p in t.parameters if p.required or p.example is not None]
        doc = {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
               "contentVersion": "1.0.0.0",
               "parameters": {p.name: {"value": _example(p)} for p in keep}}
        return "parameters.example.json", json.dumps(doc, indent=2) + "\n"
    if t.cloud == "aws":
        doc = [{"ParameterKey": p.name, "ParameterValue": str(_example(p))} for p in t.parameters]
        return "parameters.example.json", json.dumps(doc, indent=2) + "\n"
    lines = [f"{p.name} = {_tfvalue(_example(p))}" for p in t.parameters]
    return "terraform.tfvars.example", "\n".join(lines) + "\n"


def _readme(t: Template) -> str:
    r = t.raw
    out = [f"# {t.title}", "", BANNER, "", r["summary"], "",
           f"**Cloud:** {t.cloud} · **Role:** {t.role} · **Scope:** {r['scope']}", "", "## Deploy", ""]
    if "portal-ui" in t.formats or "arm" in t.formats:
        out += [f"[![Deploy to Azure](https://aka.ms/deploytoazurebutton)]({links.deploy_to_azure(t)})", ""]
    if "cloud-shell" in t.formats:
        out += [f"[![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)]({links.cloud_shell(t)})", ""]
    if "script" in t.formats:
        out += ["Or from a shell, in this folder:", "", "```bash", "./deploy.sh", "```", ""]
    out += ["## Parameters", "", "| Name | Type | Required | Description | Find it |", "|---|---|---|---|---|"]
    for p in t.parameters:
        find = f"`{_cell(p.find_it)}`" if p.find_it else ""
        out.append(f"| `{p.name}` | {p.type} | {'yes' if p.required else 'no'} | {_cell(p.description)} | {find} |")
    out += ["", "## Permissions", ""] + [f"- **{_cell(x['role'])}** on {_cell(x['where'])}: {_cell(x['why'])}" for x in r["permissions"]]
    out += ["", "## Creates", ""] + [f"- {_cell(x)}" for x in r["creates"]]
    out += ["", "## Never touches", ""] + [f"- {_cell(x)}" for x in r["never_touches"]]
    out += ["", "## Outputs", ""] + [f"- `{o}`" for o in t.outputs]
    if r.get("verify"):
        out += ["", "## Verify", "", "```bash"] + list(r["verify"]) + ["```"]
    return "\n".join(out) + "\n"


def expected_files(t: Template, arm: dict | None = None) -> dict[str, str]:
    files: dict[str, str] = {}
    if t.cloud == "azure" and "bicep" in t.formats:
        text = json.dumps(arm, indent=2) + "\n" if arm is not None else compile_arm(t)
        if "arm" in t.formats:
            files["azuredeploy.json"] = text
    example = _params_example(t, arm)
    if example:
        files[example[0]] = example[1]
    files["README.md"] = _readme(t)
    return files


def run(root: Path, check: bool) -> list[str]:
    changed: list[str] = []
    for t in load_all(root):
        for rel, content in expected_files(t).items():
            target = t.path / rel
            current = target.read_text(encoding="utf-8") if target.is_file() else None
            if current == content:
                continue
            changed.append(f"{t.cloud}/{t.id}/{rel}")
            if not check:
                target.write_text(content, encoding="utf-8")
    return changed
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tools/templates/tests/test_generate.py -q`
Expected: locally without `az`: `7 passed, 1 skipped`; in the container: `8 passed`.

- [ ] **Step 6: Commit**

```bash
git add tools/templates/links.py tools/templates/generate.py tools/templates/tests/test_generate.py
git commit -m "Generate ARM, parameter examples and READMEs from the contract, with a stale-file check"
```

---

### Task 6: Per-cloud linters

**Files:**
- Create: `tools/templates/lint.py`, `tools/templates/guard/abstract.guard`, `tools/templates/tests/test_lint.py`

**Interfaces:**
- Consumes: `Template`, `load_all` (Task 3).
- Produces:
  - `@dataclass Finding(template: str, check: str, output: str)`
  - `commands(t: Template) -> list[tuple[str, list[str], Path]]` — (check name, argv, working dir)
  - `run(root: Path) -> list[Finding]` — skips checks named in the template's `lint_skip`

- [ ] **Step 1: Write `tools/templates/guard/abstract.guard`**

```
# Baseline rules every Abstract AWS template must meet.

let queues = Resources.*[ Type == 'AWS::SQS::Queue' ]
rule sqs_queues_are_encrypted when %queues !empty {
  %queues.Properties.SqsManagedSseEnabled == true or
  %queues.Properties.KmsMasterKeyId exists
  <<SQS queues must be encrypted (SqsManagedSseEnabled or a KMS key)>>
}

let buckets = Resources.*[ Type == 'AWS::S3::Bucket' ]
rule buckets_block_public_access when %buckets !empty {
  %buckets.Properties.PublicAccessBlockConfiguration.BlockPublicAcls == true
  %buckets.Properties.PublicAccessBlockConfiguration.BlockPublicPolicy == true
  %buckets.Properties.PublicAccessBlockConfiguration.IgnorePublicAcls == true
  %buckets.Properties.PublicAccessBlockConfiguration.RestrictPublicBuckets == true
  <<S3 buckets must block all public access>>
}

let iam_policies = Resources.*[ Type == 'AWS::IAM::Policy' or Type == 'AWS::IAM::ManagedPolicy' ]
rule no_admin_wildcards when %iam_policies !empty {
  %iam_policies.Properties.PolicyDocument.Statement[*].Action != '*'
  <<IAM policies must not grant Action "*">>
}
```

- [ ] **Step 2: Write the failing tests `tools/templates/tests/test_lint.py`**

```python
from pathlib import Path

import yaml

from tools.templates import lint
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def names(t):
    return [c[0] for c in lint.commands(t)]


def test_commands_per_cloud(tree):
    assert names(load_template(tree / "azure" / "azure-source-fixture-hub")) == [
        "bicep-lint", "arm-ttk", "shellcheck"]
    assert names(load_template(tree / "aws" / "aws-source-fixture-bucket")) == [
        "cfn-lint", "cfn-guard", "shellcheck"]
    assert names(load_template(tree / "gcp" / "gcp-source-fixture-topic")) == [
        "terraform-fmt", "terraform-init", "terraform-validate", "tflint", "shellcheck"]


def test_lint_skip_removes_a_check(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["lint_skip"] = [{"check": "arm-ttk", "reason": "fixture has no resources to test"}]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    assert "arm-ttk" not in [c[0] for c in lint.commands(load_template(folder), honour_skips=True)]


def test_clean_fixtures_lint_clean(tree):
    need("cfn-lint", "cfn-guard", "terraform", "tflint", "shellcheck", "az", "pwsh")
    findings = lint.run(tree)
    assert findings == [], "\n".join(f"{f.template} {f.check}: {f.output[:400]}" for f in findings)


def test_unencrypted_queue_is_caught(tree):
    need("cfn-guard")
    cfn = tree / "aws" / "aws-source-fixture-bucket" / "template.yaml"
    cfn.write_text(cfn.read_text().replace("      SqsManagedSseEnabled: true\n", ""))
    findings = [f for f in lint.run(tree) if f.check == "cfn-guard"]
    assert findings and findings[0].template == "aws/aws-source-fixture-bucket"


def test_shell_error_is_caught(tree):
    need("shellcheck")
    (tree / "gcp" / "gcp-source-fixture-topic" / "deploy.sh").write_text(
        "#!/usr/bin/env bash\nterraform apply -var-file=terraform.tfvars $UNQUOTED\nif [ x ]\n")
    findings = [f for f in lint.run(tree) if f.check == "shellcheck"]
    assert findings and findings[0].template == "gcp/gcp-source-fixture-topic"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_lint.py -q`
Expected: FAIL — `ImportError: cannot import name 'lint'`.

- [ ] **Step 4: Write `tools/templates/lint.py`**

```python
"""Run each cloud's linters on every template and report findings by template and check."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .model import Template, load_all

GUARD_RULES = Path(__file__).parent / "guard" / "abstract.guard"
ARM_TTK = "/opt/arm-ttk/arm-ttk/arm-ttk.psd1"


@dataclass
class Finding:
    template: str
    check: str
    output: str


def _arm_ttk(folder: Path) -> list[str]:
    script = (f"Import-Module '{ARM_TTK}'; "
              f"$r = Test-AzTemplate -TemplatePath '{folder}' -File azuredeploy.json; "
              "$bad = $r | Where-Object { -not $_.Passed }; "
              "if ($bad) { $bad | ForEach-Object { $_.Name + ': ' + ($_.Errors -join '; ') }; exit 1 }")
    return ["pwsh", "-NoProfile", "-Command", script]


def commands(t: Template, honour_skips: bool = True) -> list[tuple[str, list[str], Path]]:
    d = t.path
    cmds: list[tuple[str, list[str], Path]] = []
    if t.cloud == "azure":
        if "bicep" in t.formats:
            cmds.append(("bicep-lint", ["az", "bicep", "lint", "--file", "main.bicep"], d))
        if "arm" in t.formats:
            cmds.append(("arm-ttk", _arm_ttk(d), d))
    if t.cloud == "aws" and "cloudformation" in t.formats:
        cmds.append(("cfn-lint", ["cfn-lint", "template.yaml"], d))
        cmds.append(("cfn-guard", ["cfn-guard", "validate", "--rules", str(GUARD_RULES),
                                   "--data", "template.yaml", "--show-summary", "fail"], d))
    tf_dir = d if t.cloud == "gcp" else d / "terraform"
    if "terraform" in t.formats:
        cmds += [("terraform-fmt", ["terraform", "fmt", "-check", "-recursive"], tf_dir),
                 ("terraform-init", ["terraform", "init", "-backend=false", "-input=false", "-no-color"], tf_dir),
                 ("terraform-validate", ["terraform", "validate", "-no-color"], tf_dir),
                 ("tflint", ["tflint", "--no-color"], tf_dir)]
    if "script" in t.formats:
        cmds.append(("shellcheck", ["shellcheck", "-S", "warning", "deploy.sh"], d))
    if honour_skips:
        skipped = {s["check"] for s in t.raw.get("lint_skip", [])}
        cmds = [c for c in cmds if c[0] not in skipped]
    return cmds


def run(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for t in load_all(root):
        for name, argv, cwd in commands(t):
            r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
            if r.returncode != 0:
                findings.append(Finding(f"{t.cloud}/{t.id}", name, (r.stdout + r.stderr).strip()))
    return findings
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tools/templates/tests/test_lint.py -q`
Expected in the container: `5 passed`. If `test_clean_fixtures_lint_clean` fails on an ARM-TTK rule that does not apply to an empty fixture, add a `lint_skip` entry with that rule's name and a reason to the fixture's `template.yml` — never weaken the guard rules.

- [ ] **Step 6: Commit**

```bash
git add tools/templates/lint.py tools/templates/guard tools/templates/tests/test_lint.py
git commit -m "Run bicep, ARM-TTK, cfn-lint, cfn-guard, terraform, tflint and shellcheck per template"
```

---

### Task 7: The public mirror publisher

**Files:**
- Create: `tools/templates/publish.py`, `tools/templates/tests/test_publish.py`, `docs/public/README.md`
- Move: `ci/check_links.py` → `tools/templates/check_links.py` (update the import in `.github/workflows/gate.yml` line that runs it: `python ci/check_links.py` → `python -m tools.templates.check_links`)

**Interfaces:**
- Consumes: `load_all`, `links` (Tasks 3, 5); `check_links.broken(root: Path) -> tuple[int, list[str]]`.
- Produces:
  - `DENIED: list[str]` — glob patterns never published
  - `class PublishError(Exception): problems: list[str]`
  - `build_mirror(repo_root: Path, out: Path) -> list[str]` — copies the tree, returns relative paths; raises `PublishError`
  - `check_mirror(out: Path) -> list[str]` — broken relative links plus public links that do not point at `links.MIRROR` on `links.BRANCH` or name a missing path

- [ ] **Step 1: Write the failing tests `tools/templates/tests/test_publish.py`**

```python
import shutil
from pathlib import Path

import pytest

from tools.templates import generate, publish


@pytest.fixture
def repo(tree, tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "docs" / "public").mkdir(parents=True)
    (root / "docs" / "public" / "README.md").write_text("# Public docs\n")
    (root / "LICENSE").write_text("Apache-2.0\n")
    (root / "SECURITY.md").write_text("# Security\n")
    shutil.move(str(tree), root / "templates")
    (root / "internal").mkdir()
    (root / "internal" / "notes.md").write_text("internal only\n")
    monkeypatch.setattr(generate, "compile_arm", lambda t: (t.path / "azuredeploy.json").read_text())
    generate.run(root / "templates", check=False)
    return root


def test_mirror_contains_templates_not_internal(repo, tmp_path):
    out = tmp_path / "mirror"
    files = publish.build_mirror(repo, out)
    assert "templates/aws/aws-source-fixture-bucket/template.yaml" in files
    assert "templates/azure/azure-source-fixture-hub/azuredeploy.json" in files
    assert not any(f.startswith("internal/") for f in files)
    assert not any("old-layout-folder" in f for f in files)
    assert (out / "README.md").read_text().startswith("# Abstract cloud templates")


def test_publish_refuses_denied_files(repo, tmp_path):
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "terraform.tfvars").write_text('project_id = "real"\n')
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "backend.tf").write_text("terraform {}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    joined = "\n".join(e.value.problems)
    assert "terraform.tfvars" in joined and "backend.tf" in joined


def test_tfvars_example_is_allowed(repo, tmp_path):
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/gcp/gcp-source-fixture-topic/terraform.tfvars.example" in files


def test_clean_mirror_checks_clean(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    assert publish.check_mirror(out) == []


def test_link_to_another_repo_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("abstract-cloud-templates", "abstract-gcp-templates"))
    assert any("abstract-gcp-templates" in p for p in publish.check_mirror(out))


def test_link_without_branch_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("&cloudshell_git_branch=main", ""))
    assert any("cloudshell_git_branch" in p for p in publish.check_mirror(out))


def test_link_to_missing_path_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    shutil.rmtree(out / "templates" / "gcp" / "gcp-source-fixture-topic")
    (out / "notes.md").write_text(
        "[x](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates"
        "&cloudshell_git_branch=main&cloudshell_workspace=templates/gcp/gcp-source-fixture-topic&cloudshell_tutorial=TUTORIAL.md)\n")
    assert any("gcp-source-fixture-topic" in p for p in publish.check_mirror(out))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_publish.py -q`
Expected: FAIL — `ImportError: cannot import name 'publish'`.

- [ ] **Step 3: Move the link checker and write `docs/public/README.md`**

```bash
git mv ci/check_links.py tools/templates/check_links.py
sed -i 's#python ci/check_links.py#python -m tools.templates.check_links#' .github/workflows/gate.yml
grep -n "check_links" .github/workflows/gate.yml
```
Expected: the gate line now reads `python -m tools.templates.check_links …`.

`docs/public/README.md`:
```markdown
# Public documentation

Guides that ship with the public templates repository. Each template's own README is generated
from its `template.yml`.
```

- [ ] **Step 4: Write `tools/templates/publish.py`**

```python
"""Assemble the one public mirror from templates/, public docs and generated READMEs, then check it."""
from __future__ import annotations

import fnmatch
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import links
from .check_links import broken
from .model import load_all

DENIED = ["*.tfvars", "*.tfstate", "*.tfstate.*", ".terraform", "backend.tf", "*.pem", "*.key", ".env",
          ".DS_Store", "__pycache__", "*.pyc"]
ALLOWED = ["*.tfvars.example"]
ROOT_FILES = ["LICENSE", "SECURITY.md"]
SHARED_DIRS = ["_modules", "_snippets"]


class PublishError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _denied(name: str) -> bool:
    return any(fnmatch.fnmatch(name, p) for p in DENIED) and not any(fnmatch.fnmatch(name, p) for p in ALLOWED)


def _copy_tree(src: Path, dst: Path, rel_base: Path, files: list[str], problems: list[str]) -> None:
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(rel_base)
        if any(_denied(part) for part in rel.parts):
            if p.is_file() or p.name == ".terraform":
                problems.append(f"refusing to publish {rel}")
            continue
        if p.is_file():
            target = dst / p.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            files.append(str(rel))


def _root_readme(templates) -> str:
    out = ["# Abstract cloud templates", "",
           "Deployment templates for sending AWS, Azure and Google Cloud logs to Abstract Security.", ""]
    for cloud in ("azure", "aws", "gcp"):
        group = sorted((t for t in templates if t.cloud == cloud), key=lambda t: (t.role, t.id))
        if not group:
            continue
        out += [f"## {dict(azure='Azure', aws='AWS', gcp='Google Cloud')[cloud]}", "",
                "| Template | Role | Summary |", "|---|---|---|"]
        out += [f"| [{t.title}]({links.repo_path(t)}/README.md) | {t.role} | {t.raw['summary']} |" for t in group]
        out.append("")
    return "\n".join(out)


def build_mirror(repo_root: Path, out: Path) -> list[str]:
    templates = load_all(repo_root / "templates")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files: list[str] = []
    problems: list[str] = []
    for t in templates:
        _copy_tree(t.path, out / links.repo_path(t), repo_root, files, problems)
    for cloud in ("azure", "aws", "gcp"):
        for shared in SHARED_DIRS:
            d = repo_root / "templates" / cloud / shared
            if d.is_dir():
                _copy_tree(d, out / "templates" / cloud / shared, repo_root, files, problems)
    if (repo_root / "docs" / "public").is_dir():
        _copy_tree(repo_root / "docs" / "public", out / "docs", repo_root, files, problems)
    for name in ROOT_FILES:
        if (repo_root / name).is_file():
            shutil.copy2(repo_root / name, out / name)
            files.append(name)
    (out / "README.md").write_text(_root_readme(templates), encoding="utf-8")
    files.append("README.md")
    if problems:
        raise PublishError(problems)
    return sorted(files)


_URL = re.compile(r"https://[^\s)\"'<>]+")


def check_mirror(out: Path) -> list[str]:
    _, problems = broken(out)
    problems = [f"broken relative link: {p}" for p in problems]
    for md in sorted(out.rglob("*.md")):
        for url in _URL.findall(md.read_text(encoding="utf-8")):
            rel = md.relative_to(out)
            u = urlparse(url)
            if u.netloc == "shell.cloud.google.com":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if q.get("cloudshell_git_repo") != f"https://github.com/{links.MIRROR}":
                    problems.append(f"{rel}: Cloud Shell link clones {q.get('cloudshell_git_repo')}")
                if q.get("cloudshell_git_branch") != links.BRANCH:
                    problems.append(f"{rel}: Cloud Shell link has no cloudshell_git_branch={links.BRANCH}")
                ws = q.get("cloudshell_workspace", "")
                if not (out / ws / q.get("cloudshell_tutorial", "TUTORIAL.md")).is_file():
                    problems.append(f"{rel}: Cloud Shell link opens {ws}, which has no tutorial in the mirror")
            elif u.netloc == "portal.azure.com":
                for raw in re.findall(r"https%3A%2F%2Fraw\.githubusercontent\.com[^/]+", url):
                    target = unquote(raw)
                    prefix = f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/"
                    if not target.startswith(prefix):
                        problems.append(f"{rel}: Deploy to Azure link loads {target}")
                    elif not (out / target[len(prefix):]).is_file():
                        problems.append(f"{rel}: Deploy to Azure link loads {target}, which is not in the mirror")
            elif u.netloc == "raw.githubusercontent.com" and "/IamABS3C/" in url and links.MIRROR not in url:
                problems.append(f"{rel}: raw link into another repository: {url}")
            elif u.netloc == "github.com" and "/IamABS3C/" in url and links.MIRROR not in url:
                problems.append(f"{rel}: link into another repository: {url}")
    return problems
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tools/templates/tests/test_publish.py -q`
Expected: `7 passed`.

- [ ] **Step 6: Commit**

```bash
git add tools/templates/publish.py tools/templates/check_links.py tools/templates/tests/test_publish.py docs/public .github/workflows/gate.yml
git commit -m "Assemble the one public mirror and refuse broken, foreign or branchless links"
```

---

### Task 8: CLI, CI in the dev container, and the contributor guide

**Files:**
- Create: `tools/templates/__main__.py`, `tools/templates/tests/test_cli.py`, `.github/workflows/templates.yml`, `docs/TEMPLATES.md`

**Interfaces:**
- Consumes: `load_all`, `params.check`, `generate.run`, `lint.run`, `publish.build_mirror`, `publish.check_mirror`.
- Produces: `python -m tools.templates {validate,generate,lint,publish} [--check] [--root PATH] [--out PATH]`; exit 0 clean, 1 on any problem, every problem printed one per line.

- [ ] **Step 1: Write the failing tests `tools/templates/tests/test_cli.py`**

```python
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]


def cli(*args):
    return subprocess.run([sys.executable, "-m", "tools.templates", *args], cwd=REPO, capture_output=True, text=True)


def test_validate_clean_tree(tree):
    r = cli("validate", "--root", str(tree), "--no-compile")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "3 template(s) valid" in r.stdout


def test_validate_reports_problem_and_exits_1(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["id"] = "aws-source-wrong"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    r = cli("validate", "--root", str(tree), "--no-compile")
    assert r.returncode == 1 and "aws-source-fixture-bucket" in r.stdout


def test_empty_templates_dir_is_valid(tmp_path):
    (tmp_path / "templates").mkdir()
    r = cli("validate", "--root", str(tmp_path / "templates"), "--no-compile")
    assert r.returncode == 0 and "0 template(s) valid" in r.stdout
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tools/templates/tests/test_cli.py -q`
Expected: FAIL — `No module named tools.templates.__main__`.

- [ ] **Step 3: Write `tools/templates/__main__.py`**

```python
"""python -m tools.templates {validate,generate,lint,publish}: one entry point for people and CI."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import generate, lint, params, publish
from .model import ContractError, load_all

REPO = Path(__file__).resolve().parents[2]


def _fail(problems: list[str]) -> int:
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.templates")
    ap.add_argument("command", choices=["validate", "generate", "lint", "publish"])
    ap.add_argument("--root", type=Path, default=REPO / "templates")
    ap.add_argument("--check", action="store_true", help="generate: report stale files, write nothing")
    ap.add_argument("--no-compile", action="store_true", help="validate: use committed azuredeploy.json, not az bicep")
    ap.add_argument("--out", type=Path, help="publish: where to build the mirror")
    a = ap.parse_args(argv)
    try:
        templates = load_all(a.root)
    except ContractError as e:
        return _fail(e.problems)

    if a.command == "validate":
        problems: list[str] = []
        for t in templates:
            arm = None
            if t.cloud == "azure" and a.no_compile and (t.path / "azuredeploy.json").is_file():
                arm = json.loads((t.path / "azuredeploy.json").read_text())
            problems += params.check(t, arm=arm)
        if problems:
            return _fail(problems)
        print(f"{len(templates)} template(s) valid")
        return 0
    if a.command == "generate":
        changed = generate.run(a.root, check=a.check)
        if a.check and changed:
            return _fail([f"stale or missing generated file: {c}" for c in changed])
        print(f"{len(changed)} file(s) {'stale' if a.check else 'written'}")
        return 0
    if a.command == "lint":
        findings = lint.run(a.root)
        if findings:
            return _fail([f"{f.template} {f.check}:\n{f.output}" for f in findings])
        print(f"{len(templates)} template(s) lint clean")
        return 0
    out = a.out or Path("/tmp/abstract-cloud-templates")
    try:
        files = publish.build_mirror(a.root.parent, out)
    except publish.PublishError as e:
        return _fail(e.problems)
    problems = publish.check_mirror(out)
    if problems:
        return _fail(problems)
    print(f"mirror built at {out}: {len(files)} file(s), every link resolves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest -q`
Expected locally: all pass, tool-dependent tests skipped; in the container with `REQUIRE_TOOLS=1`: all pass, none skipped.

- [ ] **Step 5: Write `.github/workflows/templates.yml`**

```yaml
name: templates
on:
  pull_request:
  push:
    branches: [main]
jobs:
  templates:
    name: templates (dev container)
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: devcontainers/ci@v0.3
        with:
          imageName: ghcr.io/iamabs3c/abstract-cloud-onboarding-dev
          push: never
          env: REQUIRE_TOOLS=1
          runCmd: |
            set -e
            bash .devcontainer/doctor.sh --check .devcontainer/tools.lock
            python -m pytest -q
            python -m tools.templates validate
            python -m tools.templates generate --check
            python -m tools.templates lint
            python -m tools.templates publish --out /tmp/mirror
```

- [ ] **Step 6: Write `docs/TEMPLATES.md`**

```markdown
# Adding, changing or removing a template

A template is one folder: `templates/<cloud>/<template-id>/`, recognised by its `template.yml`.
The id is `<cloud>-<role>-<what>[-<scope>]` and equals the folder name.

## Add

1. Create the folder and write `template.yml` (see `tools/templates/schema/template.schema.json`).
2. Write the authored files for each format:
   - Azure: `main.bicep`, `createUiDefinition.json`, `deploy.sh`
   - AWS: `template.yaml`, `deploy.sh`
   - Google Cloud: `main.tf`, `variables.tf`, `deploy.sh`, `TUTORIAL.md`
3. Generate the rest: `python -m tools.templates generate`
4. Check: `python -m tools.templates validate && python -m tools.templates lint && python -m tools.templates publish`
5. Open a PR. CI runs the same commands in the dev container.

## Change

Edit `template.yml` and the authored files, then repeat steps 3–5. Never edit `azuredeploy.json`,
`parameters.example.json`, `terraform.tfvars.example` or `README.md`: they are generated.

## Remove

Delete the folder and open a PR. It disappears from the app, the public mirror and the READMEs.

## Where to work

Open the repository in the dev container (DevPod, Codespaces or a Claude cloud environment), or run
`docker run --rm -it -v "$PWD":/w -w /w -e REQUIRE_TOOLS=1 abstract-cloud-onboarding-dev:local bash`.
```

- [ ] **Step 7: Run every command on the real repository (still empty of new-layout templates)**

Run inside the container:
```bash
python -m tools.templates validate && python -m tools.templates generate --check && python -m tools.templates lint && python -m tools.templates publish --out /tmp/mirror
```
Expected: `0 template(s) valid`, `0 file(s) stale`, `0 template(s) lint clean`, `mirror built at /tmp/mirror: 4 file(s), every link resolves` (LICENSE, SECURITY.md, docs/README.md, README.md).

- [ ] **Step 8: Commit, push and open the PR**

```bash
git add tools/templates/__main__.py tools/templates/tests/test_cli.py .github/workflows/templates.yml docs/TEMPLATES.md
git commit -m "Add the templates CLI, run it in the dev container in CI, and document how to add a template"
git push -u origin part1a/foundation
gh pr create --base main --title "Part 1A: foundation for one template standard" --body "Implements docs/superpowers/plans/2026-10-02-part1a-foundation.md."
```

- [ ] **Step 9: Merge only when every check is green**

Run: `gh pr checks` until nothing is pending. Merge with `gh pr merge --merge --delete-branch` only if every line reads `pass`. The existing `gate` jobs must still pass: nothing in the old layout changed except the link checker's path.

---

## Self-review notes

- Spec coverage for 1A: safeguard (Task 1), dev container (Task 2), `template.yml` contract (Task 3), parameter agreement across formats (Task 4), generated files never hand-edited (Task 5), per-cloud checks (Task 6), one public mirror with link checks (Task 7), CI in the container and the add/change/remove guide (Task 8). Ports (1B–1D), live canaries and cutover (1E) are separate plans.
- Coexistence: only folders with `template.yml` are templates, so the old layout and its `gate` jobs keep working until each port retires them.
