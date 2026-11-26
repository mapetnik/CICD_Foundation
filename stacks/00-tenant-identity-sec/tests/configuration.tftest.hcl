mock_provider "azuread" {}

override_data {
  target = data.azuread_group.break_glass
  values = {
    object_id = "00000000-0000-0000-0000-000000000001"
  }
}

run "uses_selected_tenant_break_glass_group" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = data.azuread_group.break_glass.display_name == local.config.stacks.tenant_identity_sec.break_glass_group_display_name
    error_message = "The break-glass group must come from the selected tenant configuration."
  }
}

run "uses_resolved_scope_configuration" {
  command = plan

  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { tenant_identity_sec = {
        enabled                        = false
        break_glass_group_display_name = "resolved-test-break-glass"
      } }
    })
  }

  assert {
    condition     = data.azuread_group.break_glass.display_name == "resolved-test-break-glass"
    error_message = "Terraform must consume the merged in-memory scope document."
  }
}
