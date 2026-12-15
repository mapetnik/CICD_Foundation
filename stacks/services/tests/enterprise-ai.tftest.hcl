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

run "combined_ai_honors_disabled_search_configuration" {
  command = plan

  variables {
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/platform-enterprise-ai.yaml")), {
      platform_ops = {
        enabled = true
        ai = merge(yamldecode(file("../../tests/fixtures/platform-enterprise-ai.yaml")).platform_ops.ai, {
          search_enabled = false
        })
      }
    }))
  }

  assert {
    condition     = local.ai_search_enabled.default == false && module.ai.default.search_service_id == null
    error_message = "A combined AI instance must not create Search when configuration disables it."
  }
}

run "ai_resolves_each_instance_region_from_subnet_codes" {
  command = plan

  variables {
    resolved_scope_json = jsonencode(merge(yamldecode(file("../../tests/fixtures/platform-enterprise-ai.yaml")), {
      platform_ops = {
        enabled = true
        ai = merge(yamldecode(file("../../tests/fixtures/platform-enterprise-ai.yaml")).platform_ops.ai, {
          instances = {
            "ne/openai-02" = {
              enabled                            = true
              kind                               = "openai"
              openai_private_endpoint_subnet_ref = "spoke-2.ne-test-snet-endpoints"
            }
          }
        })
      }
    }))
  }

  override_data {
    target = data.terraform_remote_state.runner_network[0]
    values = { outputs = { networks = {
      "spokes.northeurope.spoke-2" = {
        virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke-2"
        subnet_ids = {
          ne-test-snet-endpoints = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/spoke-2/subnets/endpoints"
        }
      }
    } } }
  }

  assert {
    condition     = contains(keys(module.ai), "ne/openai-02") && local.ai_regions["ne/openai-02"] == "northeurope"
    error_message = "AI instances must resolve their region and network from the configured subnet region code."
  }
}
