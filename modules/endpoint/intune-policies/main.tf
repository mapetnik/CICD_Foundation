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
  template_instances = length(var.template_instances) > 0 ? {
    for key, instance in var.template_instances : key => instance if instance.enabled
    } : {
    for key in var.enabled_templates : key => {
      template = key
      enabled  = true
    }
  }
}

resource "msgraph_resource" "intune_config" {
  for_each = local.template_instances

  api_version = var.graph_api_version
  url         = local.intune_templates[each.value.template].url
  body        = local.intune_templates[each.value.template].body
}

resource "msgraph_resource_action" "assign" {
  for_each = {
    for key, instance in local.template_instances : key => try(var.assignments[key], {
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
          "@odata.type" = local.intune_templates[local.template_instances[each.key].template].odata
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
