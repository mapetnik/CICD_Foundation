mock_provider "azurerm" {}

override_data {
  target = data.azurerm_management_group.landing_zone
  values = {
    id = "/providers/Microsoft.Management/managementGroups/example"
  }
}

override_module {
  target = module.logging_kv
  outputs = {
    log_analytics_workspace_name = "example"
  }
}

run "preserves_names_and_reads_environment_configuration" {
  command = plan

  variables {
    environment = "test"
  }

  assert {
    condition     = azurerm_resource_group.platform_core.name == "rg-${local.config.global.naming.workloads.platform_core}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_core}"
    error_message = "The resource group must retain the existing name."
  }

  assert {
    condition     = module.naming.stack_names.log_analytics_workspace == "log-${local.config.global.naming.workloads.platform_core}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.platform_core}"
    error_message = "The Log Analytics workspace must retain the existing name."
  }

  assert {
    condition     = length(module.key_vault_naming.stack_names.key_vault) <= 24
    error_message = "The Key Vault name must fit within 24 characters."
  }

  assert {
    condition     = local.governance_enabled ? toset(keys(module.guardrails[0].policy_definition_ids)) == toset(keys(local.config.stacks.governance.policy_definitions)) : length(module.guardrails) == 0
    error_message = "Policy definitions must come from the selected environment."
  }
}
