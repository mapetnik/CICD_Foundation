mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners"
    }
  }
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-platform/providers/Microsoft.OperationalInsights/workspaces/log-test"
    }
  }
  mock_resource "azurerm_storage_account" {
    defaults = {
      id                     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners/providers/Microsoft.Storage/storageAccounts/strunnertest"
      primary_blob_endpoint  = "https://strunnertest.blob.core.windows.net/"
      primary_queue_endpoint = "https://strunnertest.queue.core.windows.net/"
      primary_table_endpoint = "https://strunnertest.table.core.windows.net/"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners/providers/Microsoft.Network/networkSecurityGroups/nsg-test"
    }
  }
  mock_resource "azurerm_service_plan" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners/providers/Microsoft.Web/serverFarms/plan-test"
    }
  }
  mock_resource "azurerm_linux_virtual_machine_scale_set" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners/providers/Microsoft.Compute/virtualMachineScaleSets/vmss-test"
    }
  }
  mock_resource "azurerm_function_app_flex_consumption" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-test-github-runners/providers/Microsoft.Web/sites/app-test"
    }
  }
}

run "discovers_independent_runner_instances" {
  command = plan
  variables {
    environment = "test"
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/platform-runners-disabled.yaml")), {
      platform_ops = merge(yamldecode(file("../../tests/fixtures/platform-runners-disabled.yaml")).platform_ops, {
        enabled = false
        github_vmss_runners = {
          "we/runner-01" = { enabled = false, max_instances = 2 }
          "ne/runner-02" = { enabled = false, max_instances = 4 }
        }
      })
    }))
  }
  assert {
    condition     = local.settings.github_vmss_runners["we/runner-01"].max_instances == 2 && local.settings.github_vmss_runners["ne/runner-02"].max_instances == 4 && length(module.github_vmss_runners) == 0
    error_message = "Runner configurations must remain independent by region and instance."
  }
}

run "disabled_runner_has_no_resources" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition = (
      length(module.github_vmss_runners) == 0 &&
      length(azurerm_resource_group.github_runners) == 0 &&
      length(azurerm_management_lock.github_runners) == 0 &&
      length(azurerm_application_insights_workbook.github_runners) == 0 &&
      length(azurerm_monitor_scheduled_query_rules_alert_v2.github_runners) == 0 &&
      length(data.terraform_remote_state.runner_network) == 0
    )
    error_message = "The disabled runner must not create a resource or access the network backend."
  }
}

run "absent_runner_preserves_shared_logging" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-ops.yaml"
  }
  override_data {
    target = data.terraform_remote_state.platform
    values = { outputs = { log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-platform/providers/Microsoft.OperationalInsights/workspaces/log-test" } }
  }
  assert {
    condition     = length(module.github_vmss_runners) == 0 && local.logging
    error_message = "Existing platform logging must remain independent of the runner pool."
  }
}

run "suspended_runner_retains_monitoring" {
  command = apply
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-runners.yaml"
  }
  override_data {
    target = data.terraform_remote_state.platform
    values = { outputs = {
      log_analytics_workspace_id   = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-platform/providers/Microsoft.OperationalInsights/workspaces/log-test"
      managed_image_definition_ids = { github-runner-ubuntu = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-images/providers/Microsoft.Compute/galleries/gallery/images/ubuntu" }
    } }
  }
  override_data {
    target = data.terraform_remote_state.runner_network
    values = {
      outputs = {
        private_dns_zones = {
          runner = {
            blob  = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net"
            queue = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.queue.core.windows.net"
            table = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.table.core.windows.net"
            sites = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.azurewebsites.net"
          }
        }
        networks = {
          "spokes.westeurope.spoke" = {
            subnet_ids = {
              runner    = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/runner"
              functions = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/functions"
              endpoints = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/endpoints"
            }
          }
        }
      }
    }
  }
  assert {
    condition = (
      length(azurerm_application_insights_workbook.github_runners) == 1 &&
      length(azurerm_monitor_scheduled_query_rules_alert_v2.github_runners) == 3 &&
      local.runner_operations["we/runner-01"].max_instances == 5 &&
      local.runner_operations["we/runner-01"].max_image_age_days == 30 &&
      contains(keys(azurerm_monitor_scheduled_query_rules_alert_v2.github_runners), "we/runner-01/queue-timeout") &&
      azurerm_application_insights_workbook.github_runners["we/runner-01"].tags.workload == "github-vmss-runners" &&
      azurerm_resource_group.github_runners["we/runner-01"].location == "westeurope" &&
      azurerm_resource_group.github_runners["we/runner-01"].tags.cost_center == "ci" &&
      local.logging &&
      data.terraform_remote_state.runner_network[0].config["storage_account_name"] == "strepostate" &&
      length(azurerm_management_lock.github_runners) == 1
    )
    error_message = "The suspended pool must retain its workbook, alerts, and management lock."
  }
}

run "disable_existing_pool_plans_removal_without_shared_logging" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-runners-disabled.yaml"
  }
  override_data {
    target = data.terraform_remote_state.platform
    values = { outputs = { log_analytics_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-platform/providers/Microsoft.OperationalInsights/workspaces/log-test" } }
  }
  assert {
    condition = (
      length(module.github_vmss_runners) == 0 &&
      length(azurerm_management_lock.github_runners) == 0 &&
      length(azurerm_resource_group.github_runners) == 0 &&
      local.logging
    )
    error_message = "The disabled plan must remove the existing dedicated lock and pool while retaining shared logging."
  }
}
