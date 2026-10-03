#!/usr/bin/env bash
set -euo pipefail
az deployment group create --resource-group "${1:?resource group}" \
  --template-file azuredeploy.json --parameters @parameters.example.json
