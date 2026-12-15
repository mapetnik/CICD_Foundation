locals {
  intune_templates = {
    compliance-w11 = {
      body  = jsondecode(file("${path.module}/templates/compliance-w11.json"))
      url   = "deviceManagement/deviceCompliancePolicies"
      odata = "#microsoft.graph.groupAssignmentTarget"
    }
    update-ring-w365 = {
      body = jsondecode(templatefile("${path.module}/templates/update-ring-w365.json.tpl", {
        feature_updates_deferral_days = var.feature_updates_deferral_days
      }))
      url   = "deviceManagement/deviceConfigurations"
      odata = "#microsoft.graph.groupAssignmentTarget"
    }
    security-baseline = {
      body  = jsondecode(file("${path.module}/templates/security-baseline.json"))
      url   = "deviceManagement/groupPolicyConfigurations"
      odata = "#microsoft.graph.groupAssignmentTarget"
    }
    w365-provisioning = {
      body  = jsondecode(file("${path.module}/templates/w365-provisioning.json"))
      url   = "deviceManagement/virtualEndpoint/provisioningPolicies"
      odata = "#microsoft.graph.cloudPcManagementGroupAssignmentTarget"
    }
  }
}

resource "msgraph_resource" "intune_config" {
  for_each = var.enabled_templates

  api_version = var.graph_api_version
  url         = local.intune_templates[each.key].url
  body        = local.intune_templates[each.key].body
}

resource "msgraph_resource_action" "assign" {
  for_each = {
    for key in var.enabled_templates : key => try(var.assignments[key], {
      assignment_group_ids = []
      exclusion_group_ids  = []
    })
  }

  api_version  = var.graph_api_version
  resource_url = msgraph_resource.intune_config[each.key].resource_url
  action       = "assign"
  method       = "POST"
  body = {
    assignments = concat(
      [for id in sort(try(each.value.assignment_group_ids, [])) : {
        target = {
          "@odata.type" = local.intune_templates[each.key].odata
          groupId       = id
        }
      }],
      [for id in sort(try(each.value.exclusion_group_ids, [])) : {
        target = {
          "@odata.type" = "#microsoft.graph.exclusionGroupAssignmentTarget"
          groupId       = id
        }
      }]
    )
  }
}
