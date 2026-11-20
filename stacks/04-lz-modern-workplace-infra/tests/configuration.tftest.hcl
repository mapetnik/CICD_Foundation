mock_provider "azurerm" {}
mock_provider "random" {}
mock_provider "null" {}
mock_provider "local" {}
mock_provider "time" {}

override_data {
  target = data.terraform_remote_state.network
  values = {
    outputs = {
      resource_group_name  = "example"
      virtual_network_name = "example"
      virtual_network_id   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example/providers/Microsoft.Network/virtualNetworks/example"
      firewall_private_ip  = "10.0.0.4"
    }
  }
}

override_data {
  target = data.terraform_remote_state.platform_core
  values = {
    outputs = {
      log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example/providers/Microsoft.OperationalInsights/workspaces/example"
    }
  }
}

run "uses_selected_environment_workload_settings" {
  command = plan

  variables {
    environment = "test"
  }

  assert {
    condition     = local.is_w365_enabled ? module.w365_spoke_network[0].virtual_network_name == "vnet-${local.config.global.naming.workloads.w365}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}" : length(module.w365_spoke_network) == 0
    error_message = "The Windows 365 spoke must use the selected environment configuration."
  }

  assert {
    condition     = local.is_avd_enabled ? module.avd_spoke_network[0].virtual_network_name == "vnet-${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.global.naming.instances.modern_workplace}" : length(module.avd_spoke_network) == 0
    error_message = "The AVD spoke must use the selected environment configuration."
  }

  assert {
    condition     = length(module.avd_fslogix) == 0
    error_message = "AVD FSLogix storage and backup must remain disabled until enabled in the environment YAML."
  }

  assert {
    condition     = toset(keys(module.avd)) == toset([for name, pool in local.config.stacks.avd.host_pools : name if local.is_avd_enabled && pool.enabled])
    error_message = "Only host pools enabled in the selected environment may be created."
  }

  assert {
    condition     = alltrue([for name, pool in module.avd : pool.host_pool_name == "vdpool-${trimsuffix("${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${local.config.stacks.avd.host_pools[name].name_suffix}", "-")}"])
    error_message = "Each AVD host-pool instance must use its environment-defined name suffix."
  }

  assert {
    condition     = module.avd["pooled"].host_pool_name == "vdpool-${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}"
    error_message = "The existing pooled host-pool name must be preserved during the count-to-for_each migration."
  }

  assert {
    condition     = local.is_w365_enabled ? module.w365[0].fslogix_storage_account_name == local.config.global.naming.fslogix_storage_account_name : length(module.w365) == 0
    error_message = "The FSLogix storage account name must come from the selected environment."
  }
}
