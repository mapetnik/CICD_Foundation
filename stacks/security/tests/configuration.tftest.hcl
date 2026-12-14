mock_provider "azuread" {}
mock_provider "msgraph" {}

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

override_data {
  target = data.msgraph_resource.directory_pim_policy_assignment
  values = {
    output = {
      policy_id = "00000000-0000-0000-0000-000000000020"
    }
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

run "rejects_unresolved_directory_pim_policy" {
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
          policies               = { admin = { role_definition_ref = "missing" } }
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

run "resolves_directory_role_active_assignment" {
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
          active_assignments = {
            administrator = {
              role_definition_ref = "administrator"
              principal_id        = "00000000-0000-0000-0000-000000000011"
              justification       = "Approved test active assignment"
              duration            = "PT4H"
              ticket_number       = "CHG-1234"
              ticket_system       = "ServiceNow"
            }
          }
        }
      } }
    })
  }

  assert {
    condition = (
      msgraph_resource_action.directory_pim_active_assignment["administrator"].body.action == "adminAssign" &&
      msgraph_resource_action.directory_pim_active_assignment["administrator"].body.scheduleInfo.expiration.duration == "PT4H"
    )
    error_message = "Directory active assignments must reach the Graph schedule request endpoint."
  }
}

run "resolves_directory_role_policy" {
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
          policies = {
            administrator = {
              role_definition_ref = "administrator"
              activation = {
                maximum_duration      = "PT4H"
                require_approval      = true
                require_mfa           = true
                require_justification = true
                approvers = [{
                  object_id = "00000000-0000-0000-0000-000000000012"
                  type      = "group"
                }]
              }
            }
          }
        }
      } }
    })
  }

  assert {
    condition = (
      strcontains(msgraph_update_resource.directory_pim_policy["administrator"].url, "00000000-0000-0000-0000-000000000020") &&
      length(local.directory_pim_rules["administrator"]) >= 7
    )
    error_message = "Directory role policy configuration must update the discovered Graph policy."
  }
}
