#!/usr/bin/env bash
set -euo pipefail
terraform init -input=false
terraform apply -input=false -var-file=terraform.tfvars
