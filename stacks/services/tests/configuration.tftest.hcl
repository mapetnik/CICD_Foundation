variables {
  environment = "prod"
}

mock_provider "azurerm" {}

override_data {
  target = data.terraform_remote_state.platform
  values = { outputs = { log_analytics_workspace_id = null } }
}

run "platform_is_opt_in" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition     = length(azurerm_resource_group.platform) == 0
    error_message = "The default Services template must be inert."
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

