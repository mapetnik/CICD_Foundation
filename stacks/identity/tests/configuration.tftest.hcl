mock_provider "azuread" {
  mock_resource "azuread_group" {
    defaults = {
      object_id = "00000000-0000-0000-0000-000000000030"
    }
  }

  override_data {
    target = data.azuread_group.pim
    values = {
      object_id = "00000000-0000-0000-0000-000000000031"
    }
  }
}

run "uses_selected_tenant_identity" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = local.hybrid_identity.enabled == false && local.hybrid_identity.mode == "cloud_only"
    error_message = "Hybrid identity must come from the selected tenant configuration."
  }

  assert {
    condition = (length(azuread_privileged_access_group_eligibility_schedule.this) == 0 &&
      length(azuread_privileged_access_group_assignment_schedule.this) == 0 &&
    length(azuread_group_role_management_policy.this) == 0)
    error_message = "PIM resources must remain absent when disabled."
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

run "rejects_membership_to_disabled_managed_group" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = {
        identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } }
        managed_groups = {
          parent         = { enabled = true, member_group_refs = ["disabled-child"] }
          child          = { enabled = false, display_name = "disabled-child" }
          disabled-child = { enabled = false }
        }
      } }
    })
  }
  expect_failures = [terraform_data.managed_groups_validation]
}

run "resolves_multiple_group_pim_assignments" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = {
        identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } }
        pim_for_groups = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          groups = {
            operators = { group_id = "00000000-0000-0000-0000-000000000010" }
          }
          assignments = {
            operator-owner = {
              assignment_kind = "eligible"
              assignment_type = "owner"
              group_ref       = "operators"
              principal_id    = "00000000-0000-0000-0000-000000000011"
              duration        = "P30D"
              justification   = "Approved operator access"
            }
            operator-member = {
              assignment_kind = "active"
              assignment_type = "member"
              group_ref       = "operators"
              principal_id    = "00000000-0000-0000-0000-000000000012"
              expiration_date = "2030-01-01T00:00:00Z"
              justification   = "Time-limited access"
            }
          }

          policies = {
            operators = {
              group_ref = "operators"
              role_id   = "owner"
              activation = {
                maximum_duration      = "PT4H"
                require_approval      = true
                require_justification = true
                require_ticket_info   = true
                require_mfa           = true
                approvers             = [{ object_id = "00000000-0000-0000-0000-000000000020", type = "singleUser" }]
              }
              active_assignment   = { expiration_required = true, expire_after = "P90D" }
              eligible_assignment = { expiration_required = true, expire_after = "P30D" }
              notifications = {
                active_assignments = {
                  admin = { default_recipients = true, level = "Critical" }
                }
                eligible_activations = {
                  approver = { default_recipients = true, level = "All" }
                }
                eligible_assignments = {
                  assignee = { default_recipients = true, level = "All" }
                }
              }
            }
          }

        }
      } }
    })
  }

  assert {
    condition = (length(azuread_privileged_access_group_eligibility_schedule.this) == 1 &&
      length(azuread_privileged_access_group_assignment_schedule.this) == 1 &&
    length(azuread_group_role_management_policy.this) == 1)
    error_message = "Eligible and active PIM for Groups assignments must be managed independently."
  }
}

run "provisions_managed_group_for_pim_group_ref" {
  command = apply
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = {
        identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } }
        managed_groups = {
          operators = { display_name = "test-operators" }
        }
        pim_for_groups = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          assignments = {
            operator-member = {
              assignment_kind = "eligible"
              assignment_type = "member"
              group_ref       = "operators"
              principal_id    = "00000000-0000-0000-0000-000000000011"
              duration        = "P30D"
              justification   = "Approved test eligibility"
            }
          }
        }
      } }
    })
  }

  assert {
    condition = (
      azuread_group.managed["operators"].display_name == "test-operators" &&
      azuread_privileged_access_group_eligibility_schedule.this["operator-member"].group_id ==
      azuread_group.managed["operators"].object_id
    )
    error_message = "Managed group keys must resolve to their provisioned group IDs for PIM."
  }
}

run "resolves_existing_pim_group_by_name" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = {
        identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } }
        pim_for_groups = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          groups = {
            operators = { display_name = "Existing Operators" }
          }
          assignments = {
            operator-member = {
              assignment_kind = "eligible"
              assignment_type = "member"
              group_ref       = "operators"
              principal_id    = "00000000-0000-0000-0000-000000000011"
              duration        = "P30D"
              justification   = "Existing named group"
            }
          }
        }
      } }
    })
  }

  assert {
    condition = (
      data.azuread_group.pim["operators"].display_name == "Existing Operators" &&
      azuread_privileged_access_group_eligibility_schedule.this["operator-member"].group_id ==
      data.azuread_group.pim["operators"].object_id
    )
    error_message = "Existing PIM groups must resolve by unique display name."
  }
}

run "rejects_controlled_group_policy_with_different_case" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { identity = {
        identity = { hybrid_identity = { enabled = false, mode = "cloud_only" } }
        pim_for_groups = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          controlled_group_ids   = ["AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA"]
          policies = {
            controlled = {
              group_id            = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
              role_id             = "owner"
              activation          = {}
              active_assignment   = {}
              eligible_assignment = {}
            }
          }
        }
      } }
    })
  }
  expect_failures = [terraform_data.group_pim_validation]
}

