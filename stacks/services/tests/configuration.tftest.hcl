variables {
  environment = "prod"
}

mock_provider "azurerm" {}

run "platform_is_opt_in" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition     = length(azurerm_resource_group.platform) == 0 && length(module.governance) == 0 && length(module.operations) == 0
    error_message = "The default platform operations template must be inert."
  }
  assert {
    condition     = length(module.virtual_machines) == 0 && length(module.ai) == 0 && local.config.compute_vms.domain_controllers["dc-01"].private_ip_address == "10.10.2.4" && length(local.ai_settings.deployments) == 2 && local.ai_settings.search_sku == "basic"
    error_message = "The Platform Ops root must load the disabled VM and AI fragments."
  }
}

run "production_compute_fragments_define_two_dormant_zones" {
  command = plan
  variables {
    environment = "prod"
  }
  assert {
    condition = length(module.virtual_machines) == 0 && {
      for name, vm in local.config.compute_vms.domain_controllers : name => vm.zone
    } == { dc-01 = "1", dc-02 = "2" }
    error_message = "Production must keep the two configured domain controllers disabled across zones 1 and 2."
  }
}

run "windows_vm_resolves_managed_spoke_identity_subnet" {
  command = plan

  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-spoke-vm.yaml"
  }

  override_data {
    target = data.terraform_remote_state.runner_network[0]
    values = {
      outputs = {
        networks = {
          "spokes.westeurope.spoke-1" = {
            virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-1"
            subnet_ids = {
              we-test-snet-identity = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-1/subnets/we-test-snet-identity"
            }
          }
        }
      }
    }
  }

  assert {
    condition = (
      contains(keys(module.virtual_machines), "dc-01") &&
      local.virtual_machines["dc-01"].private_ip_address == "10.10.2.4" &&
      local.vm_network_refs["dc-01"] == "spokes.westeurope.spoke-1" &&
      endswith(local.vm_networks["dc-01"].subnet_ids["we-test-snet-identity"], "/virtualNetworks/spoke-1/subnets/we-test-snet-identity")
    )
    error_message = "The planned controller must use the managed Spoke-1 identity subnet and static IP."
  }
}

run "logging_and_defender_opt_in_independently" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-ops.yaml"
  }
  assert {
    condition     = length(module.logging) == 1 && length(module.governance) == 1 && length(module.operations) == 0 && length(module.ai) == 0
    error_message = "Only the selected platform capabilities should be planned."
  }
}

run "subscription_budget_defaults_work_without_platform_addons" {
  command = plan

  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-budget.yaml"
  }

  assert {
    condition     = azurerm_consumption_budget_subscription.monthly[0].amount == 500 && azurerm_consumption_budget_subscription.monthly[0].time_grain == "Monthly"
    error_message = "The enabled budget must default to 500 monthly."
  }

  assert {
    condition = toset([
      for alert in azurerm_consumption_budget_subscription.monthly[0].notification : alert.threshold
      ]) == toset([80, 100]) && alltrue([
      for alert in azurerm_consumption_budget_subscription.monthly[0].notification : contains(alert.contact_emails, "cost-alerts@example.org")
    ])
    error_message = "Both default thresholds must notify the configured mailbox."
  }

  assert {
    condition     = length(azurerm_resource_group.platform) == 0
    error_message = "A subscription budget must not provision optional platform infrastructure."
  }
}

run "platform_ops_owns_shared_image_publication" {
  command = plan

  variables {
    config_path = "../../tests/fixtures/platform-shared-images.yaml"
  }

  assert {
    condition     = azurerm_shared_image_version.published["office-worker/1.0.2"].name == "1.0.2" && azurerm_shared_image_version.published["office-worker/1.0.2"].exclude_from_latest
    error_message = "Platform Ops must own the shared Gallery publication."
  }
}

run "managed_gallery_publishes_version_without_external_definition_id" {
  command = plan
  variables {
    environment = "prod"
    config_path = "../../tests/fixtures/platform-managed-gallery.yaml"
  }
  assert {
    condition = (
      azurerm_shared_image_gallery.managed[0].name == "caf_prod_images" &&
      azurerm_shared_image.definition["office-worker"].trusted_launch_enabled &&
      azurerm_shared_image_version.published["office-worker/1.0.2"].image_name == "office-worker" &&
      azurerm_shared_image_version.published["office-worker/1.0.2"].gallery_name == "caf_prod_images"
    )
    error_message = "The managed hierarchy must publish directly to the new Gallery image definition."
  }
}
