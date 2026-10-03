#!/usr/bin/env bash
set -euo pipefail
aws cloudformation deploy --stack-name "${1:?stack name}" --template-file template.yaml \
  --parameter-overrides "$(jq -r '.[] | "\(.ParameterKey)=\(.ParameterValue)"' parameters.example.json)"
