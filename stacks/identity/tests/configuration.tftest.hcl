mock_provider "azuread" {}

run "uses_selected_tenant_identity" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = local.hybrid_identity.enabled == false && local.hybrid_identity.mode == "cloud_only"
    error_message = "Hybrid identity must come from the selected tenant configuration."
  }
}

run "uses_resolved_scope_configuration" {
  command = plan

  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = { identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } } } }
    })
  }

  assert {
    condition     = local.hybrid_identity.enabled == false && local.hybrid_identity.mode == "cloud_only"
    error_message = "Terraform must consume the merged in-memory scope document."
  }
}

run "rejects_incomplete_enabled_hybrid_identity" {
  command = plan
  variables {
    environment         = "tenant"
    resolved_scope_json = jsonencode({ stacks = { identity = { identity = { hybrid_identity = { enabled = true } } } } })
  }
  expect_failures = [terraform_data.hybrid_identity_contract]
}

