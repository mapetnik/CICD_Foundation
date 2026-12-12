locals {
  azure_pim         = try(local.settings.governance.pim, {})
  azure_pim_enabled = try(local.azure_pim.enabled, false)
  azure_pim_role_definitions = {
    for key, definition in try(local.azure_pim.role_definitions, {}) : key => definition
    if try(definition.role_definition_id, null) == null
  }
  azure_pim_assignments = {
    for key, assignment in try(local.azure_pim.assignments, {}) : key => merge(assignment, {
      role_definition_id = try(assignment.role_definition_id, data.azurerm_role_definition.pim[assignment.role_definition_ref].role_definition_id, null)
    }) if try(assignment.enabled, true) == true
  }
  azure_pim_policies = {
    for key, policy in try(local.azure_pim.policies, {}) : key => merge(policy, {
      role_definition_id = try(policy.role_definition_id, data.azurerm_role_definition.pim[policy.role_definition_ref].role_definition_id, null)
    }) if try(policy.enabled, true) == true
  }
}

data "azurerm_client_config" "pim" {}

data "azurerm_role_definition" "pim" {
  for_each = local.azure_pim_enabled ? local.azure_pim_role_definitions : {}

  name  = each.value.name
  scope = try(each.value.scope, "/subscriptions/${local.config.global.subscription_id}")
}

resource "terraform_data" "azure_pim_validation" {
  count = local.azure_pim_enabled ? 1 : 0

  lifecycle {
    precondition {
      condition     = try(local.azure_pim.license_verified, false) && try(local.azure_pim.authorization_verified, false)
      error_message = "Azure resource PIM requires verified licensing and separately authorized privileged execution."
    }
    precondition {
      condition = alltrue([
        for assignment in values(local.azure_pim_assignments) :
        assignment.scope != null && startswith(assignment.scope, "/") &&
        assignment.role_definition_id != null &&
        can(regex("^[0-9a-fA-F-]{36}$", assignment.principal_id)) &&
        contains(["eligible", "active"], assignment.assignment_kind) &&
        alltrue([for name in keys(assignment) : contains(["enabled", "assignment_kind", "scope", "role_definition_id", "role_definition_ref", "principal_id", "condition", "condition_version", "justification", "schedule", "ticket"], name)]) &&
        (assignment.assignment_kind != "active" || (try(assignment.condition, null) == null && try(assignment.condition_version, null) == null)) &&
        !contains([for id in try(local.azure_pim.controlled_principal_ids, []) : lower(id)], lower(assignment.principal_id)) &&
        lower(assignment.principal_id) != lower(data.azurerm_client_config.pim.object_id) &&
        !contains([for id in try(local.azure_pim.controlled_group_ids, []) : lower(id)], lower(assignment.principal_id)) &&
        (try(assignment.condition, null) == null || try(assignment.condition_version, null) == "2.0") &&
        ((try(assignment.schedule.duration_days, null) != null ? 1 : 0) +
          (try(assignment.schedule.duration_hours, null) != null ? 1 : 0) +
        (try(assignment.schedule.end_date_time, null) != null ? 1 : 0)) == 1 &&
        ((try(assignment.ticket.number, null) == null && try(assignment.ticket.system, null) == null) ||
        (trimspace(try(assignment.ticket.number, "")) != "" && trimspace(try(assignment.ticket.system, "")) != ""))
      ])
      error_message = "Azure resource PIM contains an unresolved, unsupported, or privilege-escalating assignment."
    }
    precondition {
      condition = alltrue([
        for policy in values(local.azure_pim_policies) :
        policy.scope != null && startswith(policy.scope, "/") && policy.role_definition_id != null &&
        alltrue([for name in keys(policy) : contains(["enabled", "scope", "role_definition_id", "role_definition_ref", "activation", "active_assignment", "eligible_assignment", "notifications"], name)]) &&
        (!try(policy.activation.require_approval, false) || length(try(policy.activation.approvers, [])) > 0) &&
        alltrue([
          for approver in try(policy.activation.approvers, []) :
          lower(approver.object_id) != lower(data.azurerm_client_config.pim.object_id) &&
          !contains([for id in try(local.azure_pim.controlled_principal_ids, []) : lower(id)], lower(approver.object_id)) &&
          !contains([for id in try(local.azure_pim.controlled_group_ids, []) : lower(id)], lower(approver.object_id))
        ]) &&
        (try(policy.activation.require_mfa, true) || try(policy.activation.authentication_context, null) != null) &&
        !(try(policy.activation.require_mfa, false) && try(policy.activation.authentication_context, null) != null) &&
        can(regex("^PT([0-9]+H|[0-9]+H[0-9]+M|[0-9]+M|1D)$", try(policy.activation.maximum_duration, "PT8H"))) &&
        alltrue([
          for value in [try(policy.active_assignment.expire_after, "P180D"), try(policy.eligible_assignment.expire_after, "P180D")] :
          contains(["P15D", "P30D", "P90D", "P180D", "P365D"], value)
        ]) &&
        alltrue([for name in keys(try(policy.notifications, {})) : contains(["active_assignments", "eligible_activations", "eligible_assignments"], name)])
      ])
      error_message = "Every Azure PIM policy requires a resolved scope and role definition and supported notification category."
    }
    precondition {
      condition = length(distinct([
        for assignment in values(local.azure_pim_assignments) :
        "${lower(assignment.scope)}:${lower(assignment.role_definition_id)}:${lower(assignment.principal_id)}:${assignment.assignment_kind}"
      ])) == length(local.azure_pim_assignments)
      error_message = "Each Azure PIM assignment must have one declarative owner."
    }
    precondition {
      condition = length(distinct([
        for policy in values(local.azure_pim_policies) :
        "${lower(policy.scope)}:${lower(policy.role_definition_id)}"
      ])) == length(local.azure_pim_policies)
      error_message = "Each Azure PIM role policy must have one declarative owner."
    }
  }
}

resource "azurerm_pim_eligible_role_assignment" "this" {
  for_each = local.azure_pim_enabled ? {
    for key, assignment in local.azure_pim_assignments : key => assignment if assignment.assignment_kind == "eligible"
  } : {}

  scope              = each.value.scope
  role_definition_id = each.value.role_definition_id
  principal_id       = each.value.principal_id
  condition          = try(each.value.condition, null)
  condition_version  = try(each.value.condition_version, null)
  justification      = try(each.value.justification, null)

  schedule {
    start_date_time = try(each.value.schedule.start_date_time, null)
    expiration {
      duration_days  = try(each.value.schedule.duration_days, null)
      duration_hours = try(each.value.schedule.duration_hours, null)
      end_date_time  = try(each.value.schedule.end_date_time, null)
    }
  }

  ticket {
    number = try(each.value.ticket.number, null)
    system = try(each.value.ticket.system, null)
  }
  depends_on = [terraform_data.azure_pim_validation]
}

resource "azurerm_pim_active_role_assignment" "this" {
  for_each = local.azure_pim_enabled ? {
    for key, assignment in local.azure_pim_assignments : key => assignment if assignment.assignment_kind == "active"
  } : {}

  scope              = each.value.scope
  role_definition_id = each.value.role_definition_id
  principal_id       = each.value.principal_id
  justification      = try(each.value.justification, null)

  schedule {
    start_date_time = try(each.value.schedule.start_date_time, null)
    expiration {
      duration_days  = try(each.value.schedule.duration_days, null)
      duration_hours = try(each.value.schedule.duration_hours, null)
      end_date_time  = try(each.value.schedule.end_date_time, null)
    }
  }

  ticket {
    number = try(each.value.ticket.number, null)
    system = try(each.value.ticket.system, null)
  }
  depends_on = [terraform_data.azure_pim_validation]
}

resource "azurerm_role_management_policy" "this" {
  for_each = local.azure_pim_enabled ? local.azure_pim_policies : {}

  scope              = each.value.scope
  role_definition_id = each.value.role_definition_id
  depends_on         = [terraform_data.azure_pim_validation]

  activation_rules {
    maximum_duration                                   = try(each.value.activation.maximum_duration, "PT8H")
    require_approval                                   = try(each.value.activation.require_approval, false)
    require_justification                              = try(each.value.activation.require_justification, true)
    require_ticket_info                                = try(each.value.activation.require_ticket_info, false)
    require_multifactor_authentication                 = try(each.value.activation.authentication_context, null) == null ? try(each.value.activation.require_mfa, true) : null
    required_conditional_access_authentication_context = try(each.value.activation.authentication_context, null)

    dynamic "approval_stage" {
      for_each = try(each.value.activation.approvers, []) != [] ? [1] : []
      content {
        dynamic "primary_approver" {
          for_each = try(each.value.activation.approvers, [])
          content {
            object_id = primary_approver.value.object_id
            type      = primary_approver.value.type
          }

        }
      }
    }

  }

  active_assignment_rules {
    expiration_required                = try(each.value.active_assignment.expiration_required, true)
    expire_after                       = try(each.value.active_assignment.expire_after, "P180D")
    require_justification              = try(each.value.active_assignment.require_justification, true)
    require_multifactor_authentication = try(each.value.active_assignment.require_mfa, true)
    require_ticket_info                = try(each.value.active_assignment.require_ticket_info, false)
  }

  eligible_assignment_rules {
    expiration_required = try(each.value.eligible_assignment.expiration_required, true)
    expire_after        = try(each.value.eligible_assignment.expire_after, "P180D")
  }

  dynamic "notification_rules" {
    for_each = try(each.value.notifications, null) != null ? [each.value.notifications] : []
    content {
      dynamic "active_assignments" {
        for_each = try([notification_rules.value.active_assignments], [])
        content {
          dynamic "admin_notifications" {
            for_each = try([active_assignments.value.admin], [])
            content {
              default_recipients    = admin_notifications.value.default_recipients
              notification_level    = admin_notifications.value.level
              additional_recipients = try(admin_notifications.value.additional_recipients, [])
            }
          }
          dynamic "approver_notifications" {
            for_each = try([active_assignments.value.approver], [])
            content {
              default_recipients    = approver_notifications.value.default_recipients
              notification_level    = approver_notifications.value.level
              additional_recipients = try(approver_notifications.value.additional_recipients, [])
            }
          }
          dynamic "assignee_notifications" {
            for_each = try([active_assignments.value.assignee], [])
            content {
              default_recipients    = assignee_notifications.value.default_recipients
              notification_level    = assignee_notifications.value.level
              additional_recipients = try(assignee_notifications.value.additional_recipients, [])
            }
          }
        }
      }
      dynamic "eligible_activations" {
        for_each = try([notification_rules.value.eligible_activations], [])
        content {
          dynamic "admin_notifications" {
            for_each = try([eligible_activations.value.admin], [])
            content {
              default_recipients    = admin_notifications.value.default_recipients
              notification_level    = admin_notifications.value.level
              additional_recipients = try(admin_notifications.value.additional_recipients, [])
            }
          }
          dynamic "approver_notifications" {
            for_each = try([eligible_activations.value.approver], [])
            content {
              default_recipients    = approver_notifications.value.default_recipients
              notification_level    = approver_notifications.value.level
              additional_recipients = try(approver_notifications.value.additional_recipients, [])
            }
          }
          dynamic "assignee_notifications" {
            for_each = try([eligible_activations.value.assignee], [])
            content {
              default_recipients    = assignee_notifications.value.default_recipients
              notification_level    = assignee_notifications.value.level
              additional_recipients = try(assignee_notifications.value.additional_recipients, [])
            }
          }
        }
      }
      dynamic "eligible_assignments" {
        for_each = try([notification_rules.value.eligible_assignments], [])
        content {
          dynamic "admin_notifications" {
            for_each = try([eligible_assignments.value.admin], [])
            content {
              default_recipients    = admin_notifications.value.default_recipients
              notification_level    = admin_notifications.value.level
              additional_recipients = try(admin_notifications.value.additional_recipients, [])
            }
          }
          dynamic "approver_notifications" {
            for_each = try([eligible_assignments.value.approver], [])
            content {
              default_recipients    = approver_notifications.value.default_recipients
              notification_level    = approver_notifications.value.level
              additional_recipients = try(approver_notifications.value.additional_recipients, [])
            }
          }
          dynamic "assignee_notifications" {
            for_each = try([eligible_assignments.value.assignee], [])
            content {
              default_recipients    = assignee_notifications.value.default_recipients
              notification_level    = assignee_notifications.value.level
              additional_recipients = try(assignee_notifications.value.additional_recipients, [])
            }
          }
        }
      }

    }
  }
}

output "azure_pim_eligible_assignment_ids" {
  value = { for key, assignment in azurerm_pim_eligible_role_assignment.this : key => assignment.id }
}

output "azure_pim_active_assignment_ids" {
  value = { for key, assignment in azurerm_pim_active_role_assignment.this : key => assignment.id }
}

output "azure_pim_policy_ids" {
  value = { for key, policy in azurerm_role_management_policy.this : key => policy.id }
}
