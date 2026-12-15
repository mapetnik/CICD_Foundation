terraform {
  required_providers {
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
    }
  }
}

variable "body" {
  type = any
}

variable "policy_kind" {
  type    = string
  default = "provisioningPolicies"
  validation {
    condition     = contains(["provisioningPolicies", "userSettings"], var.policy_kind)
    error_message = "Select provisioningPolicies or userSettings."
  }
}

variable "assignment_group_ids" {
  type    = set(string)
  default = []

  validation {
    condition     = alltrue([for id in var.assignment_group_ids : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", id))])
    error_message = "Each W365 assignment group ID must be an Entra group UUID."
  }
}

variable "exclusion_group_ids" {
  type    = set(string)
  default = []

  validation {
    condition     = alltrue([for id in var.exclusion_group_ids : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", id))])
    error_message = "Each W365 exclusion group ID must be an Entra group UUID."
  }
}

resource "msgraph_resource" "policy" {
  url  = "deviceManagement/virtualEndpoint/${var.policy_kind}"
  body = var.body
}

resource "msgraph_resource_action" "assign" {
  resource_url = msgraph_resource.policy.resource_url
  action       = "assign"
  method       = "POST"
  body = {
    assignments = concat([
      for id in sort(tolist(var.assignment_group_ids)) : {
        target = {
          "@odata.type" = "microsoft.graph.cloudPcManagementGroupAssignmentTarget"
          groupId       = id
        }
      }
      ], [
      for id in sort(tolist(var.exclusion_group_ids)) : {
        target = {
          "@odata.type" = "microsoft.graph.exclusionGroupAssignmentTarget"
          groupId       = id
        }
      }
    ])
  }
}

resource "msgraph_resource_action" "unassign_on_destroy" {
  # Reverse dependency order clears assignments before Terraform deletes the policy.
  depends_on = [msgraph_resource_action.assign]

  resource_url = msgraph_resource.policy.resource_url
  action       = "assign"
  method       = "POST"
  when         = "destroy"
  body = {
    assignments = []
  }
}

output "id" {
  value = msgraph_resource.policy.id
}
