locals {
  directory_pim         = try(local.config.stacks.security.pim, {})
  directory_pim_enabled = try(local.directory_pim.enabled, false)
  directory_pim_role_ids = {
    for key, assignment in merge(
      try(local.directory_pim.eligible_assignments, {}),
      try(local.directory_pim.active_assignments, {}),
      try(local.directory_pim.policies, {})
      ) : key => try(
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
  }
  directory_pim_eligible_assignments = {
    for key, assignment in try(local.directory_pim.eligible_assignments, {}) :
    key => merge(assignment, { role_definition_id = local.directory_pim_role_ids[key] })
    if try(assignment.enabled, true) == true
  }
  directory_pim_active_assignments = {
    for key, assignment in try(local.directory_pim.active_assignments, {}) :
    key => merge(assignment, { role_definition_id = local.directory_pim_role_ids[key] })
    if try(assignment.enabled, true) == true
  }
  directory_pim_policies = {
    for key, policy in try(local.directory_pim.policies, {}) :
    key => merge(policy, { role_definition_id = local.directory_pim_role_ids[key] })
    if try(policy.enabled, true) == true
  }
  directory_pim_rules = {
    for key, policy in local.directory_pim_policies : key => concat(
      [{
        "@odata.type"        = "#microsoft.graph.unifiedRoleManagementPolicyExpirationRule"
        id                   = "Expiration_EndUser_Assignment"
        isExpirationRequired = true
        maximumDuration      = try(policy.activation.maximum_duration, "PT8H")
        target = {
          caller           = "EndUser"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type" = "#microsoft.graph.unifiedRoleManagementPolicyEnablementRule"
        id            = "Enablement_EndUser_Assignment"
        enabledRules = compact([
          try(policy.activation.authentication_context, null) == null && try(policy.activation.require_mfa, true) ? "MultiFactorAuthentication" : null,
          try(policy.activation.require_justification, true) ? "Justification" : null,
          try(policy.activation.require_ticket_info, false) ? "Ticketing" : null
        ])
        target = {
          caller           = "EndUser"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type" = "#microsoft.graph.unifiedRoleManagementPolicyAuthenticationContextRule"
        id            = "AuthenticationContext_EndUser_Assignment"
        claimValue    = try(policy.activation.authentication_context, null)
        isEnabled     = try(policy.activation.authentication_context, null) != null
        target = {
          caller           = "EndUser"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type" = "#microsoft.graph.unifiedRoleManagementPolicyApprovalRule"
        id            = "Approval_EndUser_Assignment"
        setting = {
          approvalMode = "SingleStage"
          approvalStages = try(policy.activation.require_approval, false) ? [{
            approvalStageTimeOutInDays      = 1
            escalationApprovers             = []
            escalationTimeInMinutes         = 0
            isApproverJustificationRequired = true
            isEscalationEnabled             = false
            primaryApprovers = [
              for approver in try(policy.activation.approvers, []) : {
                id          = approver.object_id
                description = approver.type
                userType    = approver.type
              }
            ]
          }] : []
          isApprovalRequired               = try(policy.activation.require_approval, false)
          isRequestorJustificationRequired = try(policy.activation.require_justification, true)
        }
        target = {
          caller           = "EndUser"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type"        = "#microsoft.graph.unifiedRoleManagementPolicyExpirationRule"
        id                   = "Expiration_Admin_Assignment"
        isExpirationRequired = try(policy.active_assignment.expiration_required, true)
        maximumDuration      = try(policy.active_assignment.expire_after, "P180D")
        target = {
          caller           = "Admin"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type" = "#microsoft.graph.unifiedRoleManagementPolicyEnablementRule"
        id            = "Enablement_Admin_Assignment"
        enabledRules = compact([
          try(policy.active_assignment.require_mfa, true) ? "MultiFactorAuthentication" : null,
          try(policy.active_assignment.require_justification, true) ? "Justification" : null,
          try(policy.active_assignment.require_ticket_info, false) ? "Ticketing" : null
        ])
        target = {
          caller           = "Admin"
          enforcedSettings = []
          inheritable      = false
          level            = "Assignment"
          operations       = ["All"]
        }
        }, {
        "@odata.type"        = "#microsoft.graph.unifiedRoleManagementPolicyExpirationRule"
        id                   = "Expiration_Admin_Eligibility"
        isExpirationRequired = try(policy.eligible_assignment.expiration_required, true)
        maximumDuration      = try(policy.eligible_assignment.expire_after, "P180D")
        target = {
          caller           = "Admin"
          enforcedSettings = []
          inheritable      = false
          level            = "Eligibility"
          operations       = ["All"]
        }
      }],
      flatten([
        for category, target in {
          active_assignments   = ["Admin", "Assignment"]
          eligible_activations = ["EndUser", "Assignment"]
          eligible_assignments = ["Admin", "Eligibility"]
          } : [
          for configured_recipient, graph_recipient in {
            admin    = "Admin"
            approver = "Approver"
            assignee = "Requestor"
            } : {
            "@odata.type"              = "#microsoft.graph.unifiedRoleManagementPolicyNotificationRule"
            id                         = "Notification_${graph_recipient}_${target[0]}_${target[1]}"
            isDefaultRecipientsEnabled = try(policy.notifications[category][configured_recipient].default_recipients, true)
            notificationLevel          = try(policy.notifications[category][configured_recipient].level, "Critical")
            notificationRecipients     = try(policy.notifications[category][configured_recipient].additional_recipients, [])
            notificationType           = "Email"
            recipientType              = graph_recipient
            target = {
              caller           = target[0]
              enforcedSettings = []
              inheritable      = false
              level            = target[1]
              operations       = ["All"]
            }
          } if try(policy.notifications[category][configured_recipient], null) != null
        ]
      ])
    )
  }
}

data "azuread_client_config" "current" {}

data "azuread_directory_role_templates" "pim" {
  count = local.directory_pim_enabled ? 1 : 0
}

data "msgraph_resource" "directory_pim_policy_assignment" {
  for_each = local.directory_pim_enabled ? {
    for key, policy in local.directory_pim_policies : key => policy if policy.role_definition_id != null
  } : {}

  api_version = "v1.0"
  url         = "policies/roleManagementPolicyAssignments"
  query_parameters = {
    "$filter" = ["scopeId eq '/' and scopeType eq 'DirectoryRole' and roleDefinitionId eq '${each.value.role_definition_id}'"]
  }
  response_export_values = {
    policy_id = "value[0].policyId"
  }
}

resource "terraform_data" "directory_pim_validation" {
  count = local.directory_pim_enabled ? 1 : 0

  lifecycle {
    precondition {
      condition     = try(local.directory_pim.license_verified, false) && try(local.directory_pim.authorization_verified, false)
      error_message = "Directory-role PIM requires verified licensing and separately authorized privileged execution."
    }
    precondition {
      condition = alltrue(concat(
        [for assignment in values(local.directory_pim_eligible_assignments) :
          can(regex("^[0-9a-fA-F-]{36}$", assignment.principal_id)) &&
          can(regex("^[0-9a-fA-F-]{36}$", assignment.role_definition_id)) &&
          trimspace(assignment.justification) != "" &&
          alltrue([for name in keys(assignment) : contains(["enabled", "principal_id", "role_definition_id", "role_definition_ref", "directory_scope_id", "justification"], name)]) &&
          trimspace(try(assignment.directory_scope_id, "/")) != "" &&
          !contains([for id in try(local.directory_pim.controlled_principal_ids, []) : lower(id)], lower(assignment.principal_id)) &&
          lower(assignment.principal_id) != lower(data.azuread_client_config.current.object_id)
        ],
        [for assignment in values(local.directory_pim_active_assignments) :
          can(regex("^[0-9a-fA-F-]{36}$", assignment.principal_id)) &&
          can(regex("^[0-9a-fA-F-]{36}$", assignment.role_definition_id)) &&
          trimspace(assignment.justification) != "" &&
          alltrue([for name in keys(assignment) : contains(["enabled", "principal_id", "role_definition_id", "role_definition_ref", "directory_scope_id", "justification", "start_date_time", "duration", "end_date_time", "ticket_number", "ticket_system"], name)]) &&
          ((try(assignment.duration, null) != null ? 1 : 0) + (try(assignment.end_date_time, null) != null ? 1 : 0)) == 1 &&
          ((try(assignment.ticket_number, null) == null) == (try(assignment.ticket_system, null) == null)) &&
          !contains([for id in try(local.directory_pim.controlled_principal_ids, []) : lower(id)], lower(assignment.principal_id)) &&
          lower(assignment.principal_id) != lower(data.azuread_client_config.current.object_id)
        ],
        [for policy in values(local.directory_pim_policies) :
          can(regex("^[0-9a-fA-F-]{36}$", policy.role_definition_id)) &&
          alltrue([for name in keys(policy) : contains(["enabled", "role_definition_id", "role_definition_ref", "activation", "active_assignment", "eligible_assignment", "notifications"], name)]) &&
          (!try(policy.activation.require_approval, false) || length(try(policy.activation.approvers, [])) > 0) &&
          (try(policy.activation.require_mfa, true) || try(policy.activation.authentication_context, null) != null) &&
          !(try(policy.activation.require_mfa, false) && try(policy.activation.authentication_context, null) != null) &&
          alltrue([for approver in try(policy.activation.approvers, []) :
            lower(approver.object_id) != lower(data.azuread_client_config.current.object_id) &&
            !contains([for id in try(local.directory_pim.controlled_principal_ids, []) : lower(id)], lower(approver.object_id)) &&
            !contains([for id in try(local.directory_pim.controlled_group_ids, []) : lower(id)], lower(approver.object_id))
          ])
        ]
      ))
      error_message = "Directory-role PIM contains an unresolved, unsupported, or privilege-escalating declaration."
    }
    precondition {
      condition = length(distinct([
        for assignment in values(merge(local.directory_pim_eligible_assignments, local.directory_pim_active_assignments)) :
        "${lower(assignment.role_definition_id)}:${lower(assignment.principal_id)}:${lower(try(assignment.directory_scope_id, "/"))}"
      ])) == length(merge(local.directory_pim_eligible_assignments, local.directory_pim_active_assignments))
      error_message = "Each directory-role assignment must have one declarative owner."
    }
    precondition {
      condition = length(distinct([
        for policy in values(local.directory_pim_policies) : try(lower(policy.role_definition_id), "")
      ])) == length(local.directory_pim_policies)
      error_message = "Each directory-role policy must have one declarative owner."
    }
  }
}

resource "azuread_directory_role_eligibility_schedule_request" "this" {
  for_each = local.directory_pim_enabled ? {
    for key, assignment in local.directory_pim_eligible_assignments : key => assignment if assignment.role_definition_id != null
  } : {}

  principal_id       = each.value.principal_id
  role_definition_id = each.value.role_definition_id
  directory_scope_id = try(each.value.directory_scope_id, "/")
  justification      = each.value.justification
  depends_on         = [terraform_data.directory_pim_validation]
}

resource "msgraph_resource_action" "directory_pim_active_assignment" {
  for_each = local.directory_pim_enabled ? {
    for key, assignment in local.directory_pim_active_assignments : key => assignment if assignment.role_definition_id != null
  } : {}

  api_version  = "v1.0"
  resource_url = "roleManagement/directory/roleAssignmentScheduleRequests"
  method       = "POST"
  body = {
    action           = "adminAssign"
    directoryScopeId = try(each.value.directory_scope_id, "/")
    justification    = each.value.justification
    principalId      = each.value.principal_id
    roleDefinitionId = each.value.role_definition_id
    scheduleInfo = {
      startDateTime = try(each.value.start_date_time, null)
      expiration = {
        type        = try(each.value.end_date_time, null) != null ? "afterDateTime" : "afterDuration"
        duration    = try(each.value.duration, null)
        endDateTime = try(each.value.end_date_time, null)
      }
    }
    ticketInfo = try(each.value.ticket_number, null) != null ? {
      ticketNumber = each.value.ticket_number
      ticketSystem = each.value.ticket_system
    } : null
  }
  depends_on = [terraform_data.directory_pim_validation]
}

resource "msgraph_resource_action" "directory_pim_remove_active_assignment" {
  for_each = local.directory_pim_enabled ? {
    for key, assignment in local.directory_pim_active_assignments : key => assignment if assignment.role_definition_id != null
  } : {}
  when = "destroy"

  api_version  = "v1.0"
  resource_url = "roleManagement/directory/roleAssignmentScheduleRequests"
  method       = "POST"
  body = {
    action           = "adminRemove"
    directoryScopeId = try(each.value.directory_scope_id, "/")
    justification    = "Terraform removal of declarative time-limited PIM assignment"
    principalId      = each.value.principal_id
    roleDefinitionId = each.value.role_definition_id
  }
}

resource "msgraph_update_resource" "directory_pim_policy" {
  for_each = local.directory_pim_enabled ? {
    for key, policy in local.directory_pim_policies : key => policy if policy.role_definition_id != null
  } : {}

  api_version = "v1.0"
  url         = "policies/roleManagementPolicies/${data.msgraph_resource.directory_pim_policy_assignment[each.key].output.policy_id}"
  body = {
    "@odata.type" = "#microsoft.graph.unifiedRoleManagementPolicy"
    rules         = local.directory_pim_rules[each.key]
  }
  depends_on = [terraform_data.directory_pim_validation]
}

output "directory_pim_eligibility_request_ids" {
  value = { for key, request in azuread_directory_role_eligibility_schedule_request.this : key => request.id }
}

output "directory_pim_active_assignment_request_ids" {
  value = { for key, request in msgraph_resource_action.directory_pim_active_assignment : key => request.id }
}

output "directory_pim_policy_ids" {
  value = { for key, policy in msgraph_update_resource.directory_pim_policy : key => policy.id }
}
