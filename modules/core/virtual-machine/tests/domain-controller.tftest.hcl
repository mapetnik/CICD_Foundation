mock_provider "azurerm" {
  mock_resource "azurerm_resource_group_template_deployment" {
    defaults = {
      output_content = <<-JSON
        {"vmId":{"value":"/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Compute/virtualMachines/dc-01"}}
      JSON
    }
  }
}

variables {
  name                = "dc-01"
  location            = "westeurope"
  resource_group_name = "fixture"
  subnet_id           = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/fixture/providers/Microsoft.Network/virtualNetworks/test/subnets/identity"
  tags                = {}
  config              = yamldecode(file("../../../tests/fixtures/windows-vm.yaml"))
}

run "disabled_has_no_vm_or_disks" {
  command = plan
  variables {
    config = merge(yamldecode(file("../../../tests/fixtures/windows-vm.yaml")), { enabled = false })
  }
  assert {
    condition = (output.id == null && length(azurerm_resource_group_template_deployment.this) == 0 &&
      length(azurerm_network_interface.this) == 0 && length(azurerm_managed_disk.data) == 0 &&
    length(azurerm_dev_test_global_vm_shutdown_schedule.this) == 0)
    error_message = "A disabled VM creates no resources."
  }
}

run "dc_uses_key_vault_reference_and_uncached_disk" {
  command = apply

  variables {
    config = merge(yamldecode(file("../../../tests/fixtures/windows-vm.yaml")), { zone = "2" })
  }
  assert {
    condition = (azurerm_network_interface.this[0].ip_configuration[0].private_ip_address == "10.10.2.4" &&
      jsondecode(azurerm_resource_group_template_deployment.this[0].parameters_content).adminPassword.reference.secretName == "admin" &&
      jsondecode(azurerm_resource_group_template_deployment.this[0].template_content).parameters.adminPassword.type == "secureString" &&
      jsondecode(azurerm_resource_group_template_deployment.this[0].template_content).resources[0].properties.storageProfile.dataDisks[0].caching == "None" &&
      jsondecode(azurerm_resource_group_template_deployment.this[0].template_content).resources[0].properties.securityProfile.uefiSettings.vTpmEnabled &&
      jsondecode(azurerm_resource_group_template_deployment.this[0].template_content).resources[0].zones[0] == "2" &&
      azurerm_managed_disk.data["0"].zone == "2" &&
    length(azurerm_dev_test_global_vm_shutdown_schedule.this) == 1)
    error_message = "A DC must have static addressing, ARM Key Vault delivery, Trusted Launch and an uncached disk."
  }
}
