# Offline checks: no Azure login, no resources. Run: terraform init -backend=false && terraform test
mock_provider "azurerm" {}

variables {
  resource_group_name   = "abstract-sentinel"
  nativeVendors         = ["okta", "csl-cef"]
  enabledAnalyticsRules = ["finding"]
  enableAutomationRules = true
}

run "parameters_carry_the_choices" {
  command = plan

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).nativeVendors.value == ["okta", "csl-cef"]
    error_message = "parameters_content must carry nativeVendors"
  }

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).enabledAnalyticsRules.value == ["finding"]
    error_message = "parameters_content must carry enabledAnalyticsRules"
  }

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).enableAutomationRules.value == true
    error_message = "parameters_content must carry enableAutomationRules"
  }

  assert {
    condition     = !contains(keys(jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content)), "principalId")
    error_message = "an empty principalId must not be sent, so the template keeps its own default"
  }
}

run "deploys_the_solution_template" {
  command = plan

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.template_content).outputs.abstractDestination.type == "object"
    error_message = "template_content must be the solution's azuredeploy.json"
  }
}

run "extra_parameters_override" {
  command = plan

  variables {
    principalId      = "00000000-0000-0000-0000-000000000001"
    extra_parameters = { enableAsim = true, enableAutomationRules = false }
  }

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).enableAsim.value == true
    error_message = "extra_parameters must reach the template"
  }

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).enableAutomationRules.value == false
    error_message = "extra_parameters must override the named variables"
  }

  assert {
    condition     = jsondecode(azurerm_resource_group_template_deployment.solution.parameters_content).principalId.value == "00000000-0000-0000-0000-000000000001"
    error_message = "principalId must reach the template"
  }
}
