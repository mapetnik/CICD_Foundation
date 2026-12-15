variables {
  environment = "prod"
}

mock_provider "azurerm" {
  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-prod-images/providers/Microsoft.ManagedIdentity/userAssignedIdentities/image-builder"
      principal_id = "00000000-0000-0000-0000-000000000003"
    }
  }
}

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
    condition     = length(module.virtual_machines) == 0 && length(module.ai) == 0 && local.config.compute_vms.domain_controllers["dc-01"].private_ip_address == "10.10.2.4" && length(local.ai_instances["we/openai-01"].deployments) == 2 && local.ai_instances["we/search-01"].search_sku == "basic"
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

run "discovers_compute_in_multiple_regions" {
  command = plan
  variables {
    environment = "test"
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/platform-spoke-vm.yaml")), {
      compute_vms = { domain_controllers = {
        dc-01 = yamldecode(file("../../tests/fixtures/platform-spoke-vm.yaml")).compute_vms.domain_controllers["dc-01"]
        dc-02 = merge(yamldecode(file("../../tests/fixtures/platform-spoke-vm.yaml")).compute_vms.domain_controllers["dc-01"], {
          spoke_ref = "uksouth.spoke-extra", subnet_key = "uks-test-snet-identity", private_ip_address = "10.81.2.4"
        })
      } }
    }))
  }
  override_data {
    target = data.terraform_remote_state.runner_network[0]
    values = { outputs = { networks = {
      "spokes.westeurope.spoke-1" = {
        virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-1"
        subnet_ids         = { we-test-snet-identity = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-1/subnets/identity" }
      }
      "spokes.uksouth.spoke-extra" = {
        virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-extra"
        subnet_ids         = { uks-test-snet-identity = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/spoke-extra/subnets/identity" }
      }
    } } }
  }
  assert {
    condition = (toset(keys(module.virtual_machines)) == toset(["dc-01", "dc-02"]) &&
      local.vm_network_refs["dc-01"] == "spokes.westeurope.spoke-1" &&
    local.vm_network_refs["dc-02"] == "spokes.uksouth.spoke-extra")
    error_message = "Each configured VM must resolve its own regional network."
  }
}

run "image_builder_template_is_declarative_and_does_not_run_on_apply" {
  command = apply
  variables {
    environment = "prod"
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/platform-managed-gallery.yaml")), {
      global = merge(yamldecode(file("../../tests/fixtures/platform-managed-gallery.yaml")).global, {
        subscription_id = "00000000-0000-0000-0000-000000000001"
        state_backend   = { resource_group_name = "rg-state", storage_account_name = "strepostate", container_name = "tfstate" }
      })
      image_definitions = {
        office-worker = merge(yamldecode(file("../../tests/fixtures/platform-managed-gallery.yaml")).image_definitions.office-worker, {
          image_builder = {
            enabled         = true, subnet_ref = "spokes.westeurope.build.builder", vm_size = "Standard_D2s_v5"
            os_disk_size_gb = 64, timeout_minutes = 120, target_regions = ["westeurope", "northeurope"]
            source          = { type = "Marketplace", publisher = "example", offer = "example", sku = "example", version = "1.0.0" }
            customizations  = [{ type = "PowerShell", name = "prepare", inline = ["Write-Output 'fixture'"] }]
            windows_update  = { enabled = true }
            versioning      = { scheme = "Latest", major = 1 }
          }
        })
      }
    }))
  }
  override_data {
    target = data.terraform_remote_state.platform
    values = { outputs = { managed_image_definition_ids = {
      office-worker = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-prod-images/providers/Microsoft.Compute/galleries/caf_prod_images/images/office-worker"
    } } }
  }
  override_data {
    target = data.terraform_remote_state.runner_network
    values = { outputs = { networks = {
      "spokes.westeurope.build" = {
        virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/build"
        subnet_ids         = { builder = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/network/providers/Microsoft.Network/virtualNetworks/build/subnets/builder" }
      }
    } } }
  }
  assert {
    condition = (length(azurerm_user_assigned_identity.image_builder) == 1 &&
      length(azurerm_role_assignment.image_builder_gallery) == 1 && length(azurerm_role_assignment.image_builder_network) == 1 &&
      jsondecode(azurerm_resource_group_template_deployment.image_builder["office-worker"].template_content).resources[0].properties.autoRun.state == "Disabled" &&
    jsondecode(azurerm_resource_group_template_deployment.image_builder["office-worker"].template_content).resources[0].properties.customize[0].name == "prepare")
    error_message = "The enabled image must create a scoped identity and an explicitly non-running template with ordered customization."
  }
}

