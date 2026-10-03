#!/usr/bin/env bash
set -euo pipefail
az deployment sub create --location "${1:?location}" \
  --template-file azuredeploy.json --parameters @parameters.example.json
