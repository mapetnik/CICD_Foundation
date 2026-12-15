locals {
  host_configuration = try(local.config.stacks.endpoint.host_configuration, {})
  host_profiles = {
    for name, profile in try(local.host_configuration.profiles, {}) : name => profile
    if local.is_enabled && try(local.host_configuration.enabled, false) && try(profile.enabled, false)
  }
  existing_host_profile_ids = {
    for name, profile in local.host_profiles : name => try(coalesce(try(profile.existing_profile_id, null), try(profile.profile_id, null)), null)
  }
  new_host_profiles = {
    for name, profile in local.host_profiles : name => profile if local.existing_host_profile_ids[name] == null
  }
}

resource "terraform_data" "host_configuration" {
  count = try(local.host_configuration.enabled, false) ? 1 : 0

  lifecycle {
    precondition {
      condition = try(local.host_configuration.trusted_launch_enabled &&
        local.host_configuration.encryption_at_host_enabled &&
        local.host_configuration.credential_guard_enabled &&
      local.host_configuration.bitlocker_cipher == "XTS-AES-256", false)
      error_message = "Mandatory Cloud PC security baseline settings are missing."
    }
    precondition {
      condition = (length(distinct([for id in values(local.existing_host_profile_ids) : lower(id) if id != null])) ==
      length([for id in values(local.existing_host_profile_ids) : id if id != null]))
      error_message = "Each existing Intune configuration profile must have one assignment owner."
    }
    precondition {
      condition = alltrue([for profile in values(local.new_host_profiles) : try(
      length(trimspace(profile.profile_name)) > 0 && length(profile.graph_settings) > 0, false)])
      error_message = "A new Intune profile requires a display name and approved nonempty Settings Catalog definitions."
    }
  }
}

resource "msgraph_resource" "host_profile" {
  for_each    = local.new_host_profiles
  depends_on  = [terraform_data.host_configuration]
  api_version = yamldecode(file("${path.module}/../../scopes/global.yaml")).tenant.technical.graph_api.device_management
  url         = "deviceManagement/configurationPolicies"
  body = {
    name         = each.value.profile_name
    description  = "Cloud PC host baseline ${each.value.baseline_version}; release target ${each.value.feature_update_target_version}"
    platforms    = "windows10"
    technologies = "mdm"
    settings     = each.value.graph_settings
  }
}

resource "msgraph_resource_action" "host_assignments" {
  for_each     = local.host_profiles
  depends_on   = [terraform_data.host_configuration]
  api_version  = yamldecode(file("${path.module}/../../scopes/global.yaml")).tenant.technical.graph_api.device_management
  resource_url = "deviceManagement/configurationPolicies/${local.existing_host_profile_ids[each.key] != null ? local.existing_host_profile_ids[each.key] : msgraph_resource.host_profile[each.key].id}"
  action       = "assign"
  method       = "POST"
  body = {
    assignments = concat(
      [for id in sort(distinct(concat(
        try(each.value.assignment_group_ids, []),
        [for name in try(each.value.assignment_group_names, []) : data.azuread_group.endpoint[name].object_id]
        ))) : {
        target = { "@odata.type" = "#microsoft.graph.groupAssignmentTarget", groupId = id }
      }],
      [for id in sort(distinct(concat(
        try(each.value.exclusion_group_ids, []),
        [for name in try(each.value.exclusion_group_names, []) : data.azuread_group.endpoint[name].object_id]
        ))) : {
        target = { "@odata.type" = "#microsoft.graph.exclusionGroupAssignmentTarget", groupId = id }
      }]
    )
  }
}

