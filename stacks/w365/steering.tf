locals {
  user_settings = {
    for item in flatten([
      for region, policies in try(local.config.w365.user_settings_policies, {}) : [
        for name, settings in policies : { key = "${region}.${name}", settings = settings }
      ]
    ]) : item.key => item.settings if try(item.settings.enabled, false)
  }
  restore_frequencies = {
    "4" = "fourHours", "6" = "sixHours", "12" = "twelveHours", "16" = "sixteenHours", "24" = "twentyFourHours"
  }
  host_configuration = try(local.config.w365.host_configuration, {})
  provisioning_targets = flatten([
    for policy in values(local.active_policies) : [for id in concat(
      try(policy.settings.assignment_group_ids, []),
      [for name in try(policy.settings.assignment_group_names, []) : data.azuread_group.w365[name].object_id]
    ) : lower(id)]
  ])
  user_settings_targets = flatten([
    for policy in values(local.user_settings) : [for id in concat(
      try(policy.assignment_group_ids, []),
      [for name in try(policy.assignment_group_names, []) : data.azuread_group.w365[name].object_id]
    ) : lower(id)]
  ])
}

resource "terraform_data" "steering" {
  count = try(local.config.w365.policy_steering.enabled, false) || length(local.user_settings) > 0 || anytrue([
    for policy in values(local.active_policies) : try(policy.settings.persona, null) != null
  ]) ? 1 : 0

  lifecycle {
    precondition {
      condition = (length(distinct(local.provisioning_targets)) == length(local.provisioning_targets) &&
      length(distinct(local.user_settings_targets)) == length(local.user_settings_targets))
      error_message = "Cloud PC policies of the same kind must target distinct groups."
    }
    precondition {
      condition = !try(local.config.w365.policy_steering.enabled, false) || try(
        local.host_configuration.enabled &&
        local.host_configuration.trusted_launch_enabled &&
        local.host_configuration.encryption_at_host_enabled &&
      local.host_configuration.credential_guard_enabled, false)
      error_message = "Policy steering requires the enabled Cloud PC host baseline and its mandatory security flags."
    }
    precondition {
      condition = alltrue(concat(
        [for policy in values(local.active_policies) : length(setintersection(
          toset([for id in concat(try(policy.settings.assignment_group_ids, []), [for name in try(policy.settings.assignment_group_names, []) : data.azuread_group.w365[name].object_id]) : lower(id)]),
        toset([for id in concat(try(policy.settings.exclusion_group_ids, []), [for name in try(policy.settings.exclusion_group_names, []) : data.azuread_group.w365[name].object_id]) : lower(id)]))) == 0],
        [for policy in values(local.user_settings) : contains(keys(local.restore_frequencies), tostring(policy.restore_point_frequency_hours)) &&
          length(setintersection(toset([for id in concat(try(policy.assignment_group_ids, []), [for name in try(policy.assignment_group_names, []) : data.azuread_group.w365[name].object_id]) : lower(id)]),
        toset([for id in concat(try(policy.exclusion_group_ids, []), [for name in try(policy.exclusion_group_names, []) : data.azuread_group.w365[name].object_id]) : lower(id)]))) == 0]
      ))
      error_message = "Restore frequency must be supported and included groups must not also be excluded."
    }
  }
}

module "user_settings" {
  source   = "../../modules/w365/domain-w365-policy"
  for_each = local.user_settings

  depends_on  = [terraform_data.steering]
  policy_kind = "userSettings"
  assignment_group_ids = toset(concat(
    try(each.value.assignment_group_ids, []),
    [for name in try(each.value.assignment_group_names, []) : data.azuread_group.w365[name].object_id]
  ))
  exclusion_group_ids = toset(concat(
    try(each.value.exclusion_group_ids, []),
    [for name in try(each.value.exclusion_group_names, []) : data.azuread_group.w365[name].object_id]
  ))
  body = {
    displayName       = each.value.display_name
    localAdminEnabled = each.value.local_admin_enabled
    resetEnabled      = each.value.self_service_enabled
    restorePointSetting = {
      frequencyType      = lookup(local.restore_frequencies, tostring(each.value.restore_point_frequency_hours), null)
      userRestoreEnabled = each.value.self_service_enabled
    }
  }
}

output "user_settings_policy_ids" {
  value = { for key, policy in module.user_settings : key => policy.id }
}
