mock_provider "azurerm" {}
mock_provider "msgraph" {}
mock_provider "azuread" {}

run "plans_both_policy_families" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/w365-steering.yaml"
  }
  assert {
    condition = (toset(keys(module.policies)) == toset(["westeurope.policy-standard", "westeurope.policy-privileged"]) &&
      toset(keys(module.user_settings)) == toset(["westeurope.usersetting-standard", "westeurope.usersetting-privileged"]) &&
    length(terraform_data.steering) == 1)
    error_message = "Expected independently managed provisioning and user settings policies."
  }
}

run "refuses_overlap_and_insecure_host" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/w365-steering-conflict.yaml"
  }
  expect_failures = [terraform_data.steering]
}

run "hybrid_requires_enabled_tenant_contract" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/w365-hybrid-join.yaml"
  }
  expect_failures = [terraform_data.validate]
}
