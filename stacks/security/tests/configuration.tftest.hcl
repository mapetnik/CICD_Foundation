mock_provider "azuread" {}

override_data {
  target = data.azuread_group.break_glass
  values = {
    object_id = "00000000-0000-0000-0000-000000000001"
  }
}

override_data {
  target = data.azuread_directory_role_templates.pim
  values = {
    role_templates = [{
      description  = "Fixture directory role"
      display_name = "Fixture Administrator"
      object_id    = "00000000-0000-0000-0000-000000000010"
    }]
  }
}

run "uses_selected_tenant_break_glass_group" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = data.azuread_group.break_glass[0].display_name == local.config.stacks.security.break_glass_group_display_name
    error_message = "The break-glass group must come from the selected tenant configuration."
  }

  assert {
    condition     = length(azuread_directory_role_eligibility_schedule_request.this) == 0
    error_message = "Directory-role PIM must be opt-in."
  }
}

run "rejects_unsupported_directory_pim_policy" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { security = {
        enabled = false
        pim = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          unsupported_policies   = { admin = { role_definition_id = "fixture" } }
        }
      } }
    })
  }
  expect_failures = [terraform_data.directory_pim_validation]
}

run "uses_resolved_scope_configuration" {
  command = plan

  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { security = {
        enabled                        = false
        break_glass_group_display_name = "resolved-test-break-glass"
      } }
    })
  }

  assert {
    condition     = length(data.azuread_group.break_glass) == 0
    error_message = "Disabled security must not discover emergency-access resources."
  }
}

run "resolves_directory_role_name" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { security = {
        enabled = false
        pim = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          role_definitions = {
            administrator = { name = "Fixture Administrator" }
          }
          eligible_assignments = {
            administrator = {
              role_definition_ref = "administrator"
              principal_id        = "00000000-0000-0000-0000-000000000011"
              justification       = "Approved test eligibility"
            }
          }
        }
      } }
    })
  }

  assert {
    condition = (
      azuread_directory_role_eligibility_schedule_request.this["administrator"].role_definition_id ==
      "00000000-0000-0000-0000-000000000010"
    )
    error_message = "Directory role names must resolve through discovered role templates."
  }
}
