locals {
  group_pim         = try(local.config.stacks.identity.pim_for_groups, {})
  group_pim_enabled = try(local.group_pim.enabled, false)
  group_pim_existing = {
    for key, group in try(local.group_pim.groups, {}) : key => group
    if try(group.group_id, null) == null
  }
  group_pim_groups = merge(
    {
      for key, group in try(local.group_pim.groups, {}) : key => merge(group, {
        group_id = try(group.group_id, data.azuread_group.pim[key].object_id, null)
      })
    },
    { for key, group in azuread_group.managed : key => { group_id = group.object_id } }
  )
  group_pim_assignments = {
    for key, assignment in try(local.group_pim.assignments, {}) : key => merge(assignment, {
      group_id = try(assignment.group_id, local.group_pim_groups[assignment.group_ref].group_id, null)
    }) if try(assignment.enabled, true) == true
  }
  group_pim_policies = {
    for key, policy in try(local.group_pim.policies, {}) : key => merge(policy, {
      group_id = try(policy.group_id, local.group_pim_groups[policy.group_ref].group_id, null)
    }) if try(policy.enabled, true) == true
  }
}

data "azuread_client_config" "current" {}

data "azuread_group" "pim" {
  for_each = local.group_pim_existing

  display_name     = each.value.display_name
  security_enabled = true
}

resource "terraform_data" "group_pim_validation" {
  count = local.group_pim_enabled ? 1 : 0

  lifecycle {
    precondition {
      condition = alltrue([
        for key, group in try(local.group_pim.groups, {}) :
        !contains(keys(local.managed_groups), key) &&
        alltrue([for name in keys(group) : contains(["group_id", "display_name"], name)]) &&
        ((try(group.group_id, null) != null ? 1 : 0) + (try(trimspace(group.display_name), null) != null ? 1 : 0)) == 1
      ])
      error_message = "Existing PIM groups require exactly one group_id or display_name and cannot shadow a managed group."
    }
    precondition {
      condition     = try(local.group_pim.license_verified, false) && try(local.group_pim.authorization_verified, false)
      error_message = "PIM for Groups requires verified licensing and separately authorized privileged execution."
    }
    precondition {
      condition = alltrue(concat(
        [for assignment in values(local.group_pim_assignments) :
          assignment.group_id != null && can(regex("^[0-9a-fA-F-]{36}$", assignment.group_id)) &&
          can(regex("^[0-9a-fA-F-]{36}$", assignment.principal_id)) &&
          contains(["member", "owner"], assignment.assignment_type) &&
          contains(["eligible", "active"], assignment.assignment_kind) &&
          alltrue([for name in keys(assignment) : contains(["enabled", "group_id", "group_ref", "assignment_type", "assignment_kind", "principal_id", "start_date", "expiration_date", "duration", "permanent_assignment", "justification", "ticket_number", "ticket_system"], name)]) &&
          (try(assignment.permanent_assignment, false) == false) &&
          ((try(assignment.duration, null) != null ? 1 : 0) + (try(assignment.expiration_date, null) != null ? 1 : 0)) == 1 &&
          !contains([for id in try(local.group_pim.controlled_principal_ids, []) : lower(id)], lower(assignment.principal_id)) &&
          lower(assignment.principal_id) != lower(data.azuread_client_config.current.object_id) &&
        !contains([for id in try(local.group_pim.controlled_group_ids, []) : lower(id)], lower(assignment.group_id))],
        [for policy in values(local.group_pim_policies) :
          policy.group_id != null && contains(["member", "owner"], policy.role_id) &&
          !contains([for id in try(local.group_pim.controlled_group_ids, []) : lower(id)], lower(policy.group_id)) &&
          alltrue([for name in keys(policy) : contains(["enabled", "group_id", "group_ref", "role_id", "activation", "active_assignment", "eligible_assignment", "notifications"], name)]) &&
          (!try(policy.activation.require_approval, false) || length(try(policy.activation.approvers, [])) > 0) &&
          alltrue([
            for approver in try(policy.activation.approvers, []) :
            lower(approver.object_id) != lower(data.azuread_client_config.current.object_id) &&
            !contains([for id in try(local.group_pim.controlled_principal_ids, []) : lower(id)], lower(approver.object_id)) &&
            !contains([for id in try(local.group_pim.controlled_group_ids, []) : lower(id)], lower(approver.object_id))
          ]) &&
          (try(policy.activation.require_mfa, true) || try(policy.activation.authentication_context, null) != null) &&
          !(try(policy.activation.require_mfa, false) && try(policy.activation.authentication_context, null) != null) &&
          can(regex("^PT([0-9]+H|[0-9]+H[0-9]+M|[0-9]+M|1D)$", try(policy.activation.maximum_duration, "PT8H"))) &&
        alltrue([for name in keys(try(policy.notifications, {})) : contains(["active_assignments", "eligible_activations", "eligible_assignments"], name)])]
      ))
      error_message = "PIM for Groups contains an unresolved, unsupported, or privilege-escalating reference or notification category."
    }
    precondition {
      condition = length(distinct([
        for assignment in values(local.group_pim_assignments) :
        "${lower(assignment.group_id)}:${assignment.assignment_type}:${assignment.assignment_kind}:${lower(assignment.principal_id)}"
      ])) == length(local.group_pim_assignments)
      error_message = "Each PIM for Groups assignment must have one declarative owner."
    }
    precondition {
      condition = length(distinct([
        for policy in values(local.group_pim_policies) :
        "${lower(policy.group_id)}:${lower(policy.role_id)}"
      ])) == length(local.group_pim_policies)
      error_message = "Each PIM for Groups role policy must have one declarative owner."
    }
  }
}

resource "azuread_privileged_access_group_eligibility_schedule" "this" {
  for_each = local.group_pim_enabled ? {
    for key, assignment in local.group_pim_assignments : key => assignment if assignment.assignment_kind == "eligible"
  } : {}

  group_id             = each.value.group_id
  principal_id         = each.value.principal_id
  assignment_type      = each.value.assignment_type
  start_date           = try(each.value.start_date, null)
  expiration_date      = try(each.value.expiration_date, null)
  duration             = try(each.value.duration, null)
  permanent_assignment = try(each.value.permanent_assignment, null)
  justification        = try(each.value.justification, null)
  ticket_number        = try(each.value.ticket_number, null)
  ticket_system        = try(each.value.ticket_system, null)
  depends_on           = [terraform_data.group_pim_validation]
}

resource "azuread_privileged_access_group_assignment_schedule" "this" {
  for_each = local.group_pim_enabled ? {
    for key, assignment in local.group_pim_assignments : key => assignment if assignment.assignment_kind == "active"
  } : {}

  group_id             = each.value.group_id
  principal_id         = each.value.principal_id
  assignment_type      = each.value.assignment_type
  start_date           = try(each.value.start_date, null)
  expiration_date      = try(each.value.expiration_date, null)
  duration             = try(each.value.duration, null)
  permanent_assignment = try(each.value.permanent_assignment, null)
  justification        = try(each.value.justification, null)
  ticket_number        = try(each.value.ticket_number, null)
  ticket_system        = try(each.value.ticket_system, null)
  depends_on           = [terraform_data.group_pim_validation]
}

resource "azuread_group_role_management_policy" "this" {
  for_each = local.group_pim_enabled ? local.group_pim_policies : {}

  group_id   = each.value.group_id
  role_id    = each.value.role_id
  depends_on = [terraform_data.group_pim_validation]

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
    expire_after                       = try(each.value.active_assignment.expire_after, "P365D")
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

output "group_pim_eligible_assignment_ids" {
  value = { for key, assignment in azuread_privileged_access_group_eligibility_schedule.this : key => assignment.id }
}

output "group_pim_active_assignment_ids" {
  value = { for key, assignment in azuread_privileged_access_group_assignment_schedule.this : key => assignment.id }
}

output "group_pim_policy_ids" {
  value = { for key, policy in azuread_group_role_management_policy.this : key => policy.id }
}

output "group_pim_group_ids" {
  value = { for key, group in local.group_pim_groups : key => group.group_id }
}
