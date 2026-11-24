mock_provider "azurerm" {
  mock_resource "azurerm_virtual_desktop_host_pool" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.DesktopVirtualization/hostPools/test"
    }
  }
  mock_resource "azurerm_virtual_desktop_application_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.DesktopVirtualization/applicationGroups/test"
    }
  }
  mock_resource "azurerm_virtual_desktop_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.DesktopVirtualization/workspaces/test"
    }
  }
}

run "target_finance_host_pool" {
  command = plan
  plan_options {
    target = [module.hostpools["westeurope.pool-finance"]]
  }
  variables {
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = azurerm_resource_group.avd["westeurope"].name == "rg-example-avd-prod-weu-001"
    error_message = "The targeted host pool must include its regional resource group."
  }
}

run "enabled_avd_graph" {
  command = apply
  variables {
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = toset(keys(module.hostpools)) == toset(["westeurope.pool-finance", "westeurope.pool-dev", "eastus.pool-dev"])
    error_message = "All and only enabled host pools must be planned."
  }
  assert {
    condition     = toset(keys(module.appgroups)) == toset(["westeurope.ag-finance"]) && toset(keys(module.workspaces)) == toset(["westeurope.ws-finance"])
    error_message = "Only enabled application groups and workspaces must be planned."
  }
}

run "disabling_one_pool_keeps_the_other" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/partial-domains.yaml"
  }
  assert {
    condition     = toset(keys(module.hostpools)) == toset(["westeurope.pool-dev"])
    error_message = "Disabling finance must leave the development pool in the desired configuration."
  }
}

run "disabled_avd_instances_are_absent" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/disabled-domains.yaml"
  }

  assert {
    condition     = length(module.hostpools) == 0 && length(module.appgroups) == 0 && length(module.workspaces) == 0
    error_message = "Disabled AVD instances must not remain in the desired configuration."
  }
}

run "invalid_enabled_flag_is_rejected" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/invalid-flags.yaml"
  }

  expect_failures = [terraform_data.validate]
}

run "removed_or_null_maps_are_empty" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/empty-domains.yaml"
  }

  assert {
    condition     = length(module.hostpools) == 0 && length(module.appgroups) == 0 && length(module.workspaces) == 0
    error_message = "Removed or null maps must produce an empty desired configuration."
  }
}

run "test_environment_names_are_isolated" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = azurerm_resource_group.avd["westeurope"].name == "rg-example-avd-test-weu-001"
    error_message = "Test resources must not use production names."
  }
}

run "pinned_gallery_publication" {
  command = plan

  variables {
    config_path = "../../tests/fixtures/avd-image-version.yaml"
  }

  override_data {
    target = data.terraform_remote_state.network[0]
    values = {
      outputs = {
        networks = {
          "spokes.westeurope.spoke-1" = {
            subnet_ids = {
              workload = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/spoke/subnets/workload"
            }
          }
        }
      }
    }
  }

  override_resource {
    target = azurerm_shared_image_version.published["office-worker/1.0.2"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/images/providers/Microsoft.Compute/galleries/catalog/images/windows/versions/1.0.2"
    }
  }

  assert {
    condition     = local.hostpool_settings["westeurope.pool-finance"].registration_token_expiration == "2027-02-17T00:00:00Z" && azurerm_shared_image_version.published["office-worker/1.0.2"].name == "1.0.2" && azurerm_shared_image_version.published["office-worker/1.0.2"].exclude_from_latest
    error_message = "The host pool must use the shared YAML expiration and the exact Gallery version."
  }
}

run "loads_split_environment" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition     = local.config.global.environment == "test" && can(local.config.network.hubs.westeurope) && can(local.config.avd.hostpools.westeurope) && can(local.config.w365.provisioning_policies.westeurope) && can(local.config.avd.defaults.registration_token_expiration)
    error_message = "The default loader must merge global and all three domain parameter files."
  }
}
