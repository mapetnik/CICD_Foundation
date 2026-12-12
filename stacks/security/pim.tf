locals {
  directory_pim         = try(local.config.stacks.security.pim, {})
  directory_pim_enabled = try(local.directory_pim.enabled, false)
  directory_pim_eligible_assignments = {
    for key, assignment in try(local.directory_pim.eligible_assignments, {}) : key => merge(assignment, {
      role_definition_id = try(
        assignment.role_definition_id,
        one([
          for role in data.azuread_directory_role_templates.pim[0].role_templates :
          role.object_id if role.display_name == try(
            local.directory_pim.role_definitions[assignment.role_definition_ref].name,
            assignment.role_definition_ref
          )
        ]),
        null
      )
    })
    if try(assignment.enabled, true) == true
  }
}

data "azuread_client_config" "current" {}

data "azuread_directory_role_templates" "pim" {
  count = local.directory_pim_enabled ? 1 : 0
}

resource "terraform_data" "directory_pim_validation" {
  count = local.directory_pim_enabled ? 1 : 0

  lifecycle {
    precondition {
      condition     = try(local.directory_pim.license_verified, false) && try(local.directory_pim.authorization_verified, false)
      error_message = "Directory-role PIM requires verified licensing and separately authorized privileged execution."
    }
    precondition {
      condition     = length(try(local.directory_pim.unsupported_active_assignments, {})) == 0
      error_message = "AzureAD 3.10.0 cannot declaratively create time-limited active directory-role schedules."
    }
    precondition {
      condition     = length(try(local.directory_pim.unsupported_policies, {})) == 0
      error_message = "AzureAD 3.10.0 cannot manage directory-role PIM role-management policies."
    }
    precondition {
      condition = alltrue([
        for assignment in values(local.directory_pim_eligible_assignments) :
        can(regex("^[0-9a-fA-F-]{36}$", assignment.principal_id)) &&
        can(regex("^[0-9a-fA-F-]{36}$", assignment.role_definition_id)) &&
        trimspace(assignment.justification) != "" &&
        alltrue([for name in keys(assignment) : contains(["enabled", "principal_id", "role_definition_id", "role_definition_ref", "directory_scope_id", "justification"], name)]) &&
        trimspace(try(assignment.directory_scope_id, "/")) != "" &&
        !contains([for id in try(local.directory_pim.controlled_principal_ids, []) : lower(id)], lower(assignment.principal_id)) &&
        lower(assignment.principal_id) != lower(data.azuread_client_config.current.object_id)
      ])
      error_message = "Directory-role eligibility contains an unresolved or privilege-escalating assignment."
    }
    precondition {
      condition = length(distinct([
        for assignment in values(local.directory_pim_eligible_assignments) :
        "${lower(assignment.role_definition_id)}:${lower(assignment.principal_id)}:${lower(try(assignment.directory_scope_id, "/"))}"
      ])) == length(local.directory_pim_eligible_assignments)
      error_message = "Each directory-role eligibility assignment must have one declarative owner."
    }
  }
}

resource "azuread_directory_role_eligibility_schedule_request" "this" {
  for_each = local.directory_pim_enabled ? local.directory_pim_eligible_assignments : {}

  principal_id       = each.value.principal_id
  role_definition_id = each.value.role_definition_id
  directory_scope_id = try(each.value.directory_scope_id, "/")
  justification      = each.value.justification
  depends_on         = [terraform_data.directory_pim_validation]
}

output "directory_pim_eligibility_request_ids" {
  value = { for key, request in azuread_directory_role_eligibility_schedule_request.this : key => request.id }
}
