#!/usr/bin/env bash
# Install every tool the templates are built and checked with, at pinned versions.
# Used by the Dockerfile and, unchanged, as the setup script of non-container environments.
set -euo pipefail
TERRAFORM_VERSION=1.15.8
TFLINT_VERSION=0.64.0
BICEP_VERSION=v0.47.16
# Pinned commit, not a floating branch (review I10): ARMTTK_REF was "master", so every build
# could silently pick up a different arm-ttk than the one tools.lock records and `doctor.sh`
# checks against. Full 40-char SHA for the short form recorded in tools.lock (0ec9a41), resolved
# with `git fetch --depth 1 origin <sha>` from a blobless clone -- `git ls-remote` only lists ref
# tips, which 0ec9a41 need not still be, and `git clone --branch` cannot take a SHA at all.
ARMTTK_REF=0ec9a41a4503e970a0ec8efb0cd08415cc172175
AZURE_CLI_VERSION=2.90.0-1~bookworm
AWSCLI_VERSION=2.37.9
CFN_GUARD_VERSION=3.2.1
GCLOUD_VERSION=587.0.0-0
NODE_VERSION=22.23.3-1nodesource1
SHELLCHECK_VERSION=0.9.0-1
# poppler-utils: tools.templates publish reads a PDF's text with pdftotext (a PDF's bytes hide names from the leak gate)
POPPLER_VERSION=22.12.0-2+deb12u2
arch=$(dpkg --print-architecture)            # amd64 | arm64

# The base devcontainer image ships a pre-existing apt source for Yarn with no valid
# signing key, which fails `apt-get update` for every repo in this step, not just its own.
# `find` (unlike a glob with no match) exits 0 when nothing matches, and `|| true` covers
# any other case (e.g. the directory itself is gone), so this is safe the day the base
# image stops shipping that source.
find /etc/apt/sources.list.d -name '*.list' -exec grep -l yarnpkg {} + 2>/dev/null | xargs -r rm -f || true

apt-get update -qq
apt-get install -y -qq --no-install-recommends curl unzip git jq ca-certificates gnupg lsb-release
apt-get install -y -qq --no-install-recommends shellcheck="${SHELLCHECK_VERSION}" poppler-utils="${POPPLER_VERSION}"

# Terraform
curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_linux_${arch}.zip" -o /tmp/tf.zip
unzip -o -q /tmp/tf.zip -d /usr/local/bin && rm /tmp/tf.zip

# TFLint
curl -fsSL "https://github.com/terraform-linters/tflint/releases/download/v${TFLINT_VERSION}/tflint_linux_${arch}.zip" -o /tmp/tflint.zip
unzip -o -q /tmp/tflint.zip -d /usr/local/bin && rm /tmp/tflint.zip

# Azure CLI (pinned; the aka.ms/InstallAzureCLIDeb one-liner always installs latest, so the
# Microsoft apt repo is wired up by hand here to pin an exact package version) + pinned Bicep
mkdir -p /etc/apt/keyrings
curl -sLS https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /etc/apt/keyrings/microsoft.gpg
chmod go+r /etc/apt/keyrings/microsoft.gpg
echo "deb [arch=${arch} signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/repos/azure-cli/ $(lsb_release -cs) main" > /etc/apt/sources.list.d/azure-cli.list
apt-get update -qq
apt-get install -y -qq azure-cli="${AZURE_CLI_VERSION}"
az bicep install --version "${BICEP_VERSION}"

# PowerShell + ARM-TTK
curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v7.6.2/powershell-7.6.2-linux-$( [ "$arch" = amd64 ] && echo x64 || echo arm64 ).tar.gz" -o /tmp/pwsh.tgz
mkdir -p /opt/powershell && tar -xzf /tmp/pwsh.tgz -C /opt/powershell && ln -sf /opt/powershell/pwsh /usr/local/bin/pwsh && rm /tmp/pwsh.tgz
mkdir -p /opt/arm-ttk
git -C /opt/arm-ttk init -q
git -C /opt/arm-ttk remote add origin https://github.com/Azure/arm-ttk
git -C /opt/arm-ttk fetch --depth 1 origin "${ARMTTK_REF}"
git -C /opt/arm-ttk checkout -q FETCH_HEAD

# AWS CLI v2 (pinned, versioned installer archive instead of the floating "latest" alias)
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-$( [ "$arch" = amd64 ] && echo x86_64 || echo aarch64 )-${AWSCLI_VERSION}.zip" -o /tmp/aws.zip
unzip -q /tmp/aws.zip -d /tmp && /tmp/aws/install --update && rm -rf /tmp/aws /tmp/aws.zip

# cfn-guard 3 (pinned release tarball instead of the floating install-guard.sh script)
cfn_guard_arch=$( [ "$arch" = amd64 ] && echo x86_64 || echo aarch64 )
curl -fsSL "https://github.com/aws-cloudformation/cloudformation-guard/releases/download/${CFN_GUARD_VERSION}/cfn-guard-v3-${cfn_guard_arch}-linux-latest.tar.gz" -o /tmp/cfn-guard.tar.gz
tar -xzf /tmp/cfn-guard.tar.gz -C /tmp
cp "/tmp/cfn-guard-v3-${cfn_guard_arch}-linux-latest/cfn-guard" /usr/local/bin/cfn-guard
rm -rf /tmp/cfn-guard.tar.gz "/tmp/cfn-guard-v3-${cfn_guard_arch}-linux-latest"

# Google Cloud CLI (pinned)
curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" > /etc/apt/sources.list.d/google-cloud-sdk.list
apt-get update -qq && apt-get install -y -qq google-cloud-cli="${GCLOUD_VERSION}"

# Node (pinned) + pnpm 11.6.0
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt-get install -y -qq nodejs="${NODE_VERSION}"
npm install -g pnpm@11.6.0

rm -rf /var/lib/apt/lists/*
