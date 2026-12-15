variables {
  environment = "prod"
}

mock_provider "msgraph" {}
mock_provider "azuread" {}
mock_provider "azurerm" {
  mock_resource "azurerm_storage_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.Storage/storageAccounts/testw365storage001"
    }
  }
}

run "enabled_policy" {
  command = apply
  variables {
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = toset(keys(module.policies)) == toset(["westeurope.policy-standard"]) && toset(keys(module.storage)) == toset(["westeurope.policy-standard"])
    error_message = "Only enabled W365 policies must be planned."
  }
}

run "disabling_storage_keeps_the_policy" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/partial-domains.yaml"
  }
  assert {
    condition     = toset(keys(module.policies)) == toset(["westeurope.policy-standard"]) && length(module.storage) == 0
    error_message = "Disabling storage must leave the enabled policy in the desired configuration."
  }
}

run "disabled_policy_is_absent" {
  command = plan
  variables {
    config_path = "../../tests/fixtures/disabled-domains.yaml"
  }

  assert {
    condition     = length(module.policies) == 0 && length(module.storage) == 0
    error_message = "Disabled policies must not remain in the desired configuration."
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
    condition     = length(module.policies) == 0
    error_message = "A removed or null policy map must produce an empty desired configuration."
  }
}

run "test_environment_names_are_isolated" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/domains.yaml"
  }
  assert {
    condition     = azurerm_resource_group.storage["westeurope"].name == "rg-example-w365-test-weu-001"
    error_message = "Test resources must not use production names."
  }
}

run "loads_split_environment" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition     = local.config.global.environment == "test" && can(local.config.w365.provisioning_policies.westeurope) && can(local.config.w365.user_settings_policies.westeurope) && can(local.config.w365.host_configuration.enabled)
    error_message = "The W365 loader must retain global settings, provisioning policies, user settings, and host configuration."
  }
}
