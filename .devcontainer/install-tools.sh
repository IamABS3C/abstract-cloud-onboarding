#!/usr/bin/env bash
# Install every tool the templates are built and checked with, at pinned versions.
# Used by the Dockerfile and, unchanged, as the setup script of non-container environments.
set -euo pipefail
TERRAFORM_VERSION=1.15.8
TFLINT_VERSION=0.64.0
BICEP_VERSION=v0.47.16
ARMTTK_REF=master
arch=$(dpkg --print-architecture)            # amd64 | arm64

# The base devcontainer image ships a pre-existing apt source for Yarn with no valid
# signing key, which fails `apt-get update` for every repo in this step, not just its own.
# `find` (unlike a glob with no match) exits 0 when nothing matches, and `|| true` covers
# any other case (e.g. the directory itself is gone), so this is safe the day the base
# image stops shipping that source.
find /etc/apt/sources.list.d -name '*.list' -exec grep -l yarnpkg {} + 2>/dev/null | xargs -r rm -f || true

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
