mock_provider "azurerm" {}

variables {
  pool = {
    name            = "vmss-runner-test"
    location        = "westeurope"
    resource_group  = "rg-runner-test"
    source_image_id = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-images/providers/Microsoft.Compute/galleries/images/images/ubuntu/versions/1.0.0"
    subnet_id       = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-runners"
    tags            = {}
  }
}

run "starts_empty_with_ephemeral_disk_and_no_overprovision" {
  command = plan

  assert {
    condition = (
      azurerm_linux_virtual_machine_scale_set.runner.instances == 0 &&
      !azurerm_linux_virtual_machine_scale_set.runner.overprovision &&
      azurerm_linux_virtual_machine_scale_set.runner.disable_password_authentication &&
      alltrue([for rule in azurerm_network_security_group.runner.security_rule :
        rule.direction == "Inbound" && rule.access == "Deny" && rule.destination_port_range == "*"
      ]) &&
      azurerm_linux_virtual_machine_scale_set.runner.os_disk[0].diff_disk_settings[0].placement == "ResourceDisk"
    )
    error_message = "The Uniform pool must start empty with a local ResourceDisk and no overprovisioning."
  }
}

run "compute_only_has_no_runtime_deployment_targets" {
  command = plan

  assert {
    condition     = length(output.deployment_targets.apps) == 0 && output.deployment_targets.storage_id == null
    error_message = "A pool without Functions must not expose publishing targets."
  }
}

run "flex_exposes_only_webhook_ingress" {
  command = plan

  variables {
    functions = {
      subnet_id          = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-functions"
      endpoint_subnet_id = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-endpoints"
      storage_dns_zones = {
        blob  = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net"
        queue = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.queue.core.windows.net"
        table = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.table.core.windows.net"
        sites = "/subscriptions/${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_subscription}/resourceGroups/rg-network/providers/Microsoft.Network/privateDnsZones/privatelink.azurewebsites.net"
      }
      webhook_secret_uri               = jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_webhook_uri
      webhook_secondary_secret_uri     = "${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_webhook_uri}-secondary"
      secondary_signing_key_secret_uri = "${jsondecode(file("../../../tests/fixtures/module-identities.json")).runner_webhook_uri}-signing"
      repository_id                    = 1
      installation_id                  = 2
    }
  }

  assert {
    condition = (
      azurerm_function_app_flex_consumption.runner["ingress"].public_network_access_enabled &&
      !azurerm_function_app_flex_consumption.runner["control"].public_network_access_enabled &&
      !azurerm_function_app_flex_consumption.runner["reaper"].public_network_access_enabled &&
      !azurerm_storage_account.runner[0].public_network_access_enabled &&
      strcontains(azurerm_function_app_flex_consumption.runner["ingress"].app_settings["RUNNER_WEBHOOK_SECONDARY_SECRET"], "-secondary") &&
      !contains(keys(azurerm_function_app_flex_consumption.runner["control"].app_settings), "RUNNER_WEBHOOK_SECONDARY_SECRET") &&
      !contains(keys(azurerm_function_app_flex_consumption.runner["ingress"].app_settings), "RUNNER_GITHUB_APP_SECONDARY_KEY") &&
      strcontains(azurerm_function_app_flex_consumption.runner["reaper"].app_settings["RUNNER_GITHUB_APP_SECONDARY_KEY"], "-signing") &&
      length(azurerm_private_endpoint.control) == 1 &&
      length(azurerm_private_endpoint.reaper) == 1 &&
      toset(keys(output.deployment_targets.apps)) == toset(["ingress", "control", "reaper"]) &&
      alltrue([for role, app in azurerm_function_app_flex_consumption.runner :
        app.storage_authentication_type == "SystemAssignedIdentity" &&
        azurerm_storage_container.deployment[role].name == "deploy-${role}"
      ])
    )
    error_message = "Only the webhook receiver has public ingress."
  }
}
