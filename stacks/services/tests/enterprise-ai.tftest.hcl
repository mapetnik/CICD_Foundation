mock_provider "azurerm" {}

override_data {
  target = data.terraform_remote_state.platform
  values = { outputs = { log_analytics_workspace_id = null } }
}

variables {
  environment = "test"
  config_path = "../../tests/fixtures/platform-enterprise-ai.yaml"
}

override_data {
  target = data.terraform_remote_state.runner_network[0]
  values = {
    outputs = {
      networks = {
        "spokes.westeurope.spoke-1" = {
          virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke"
          subnet_ids = {
            we-test-snet-endpoints = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke/subnets/endpoints"
          }
        }
      }
    }
  }
}

run "ai_resolves_caf_endpoint_through_network_state" {
  command = plan

  assert {
    condition     = endswith(local.ai_subnets["default"].openai, "/subnets/endpoints") && endswith(local.ai_virtual_networks["default"].openai, "/virtualNetworks/spoke") && length(module.ai) == 1
    error_message = "AI must use the resolved Network state VNet and subnet."
  }
}

run "ai_rejects_public_access" {
  command = plan

  variables {
    config_path = "../../tests/fixtures/platform-enterprise-ai-public.yaml"
  }

  expect_failures = [terraform_data.ai_guard]
}
