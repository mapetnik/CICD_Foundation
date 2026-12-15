# Company-standard Zero Trust Conditional Access policies.
locals {
  compatibility_policies = merge(
    var.enable_require_mfa ? {
      require_mfa = {
        display_name      = "CA001 - Require MFA for all users"
        built_in_controls = ["mfa"]
      }
    } : {},
    var.enable_require_compliant_device ? {
      require_compliant_device = {
        display_name      = "CA002 - Require compliant device for cloud apps"
        built_in_controls = ["compliantDevice"]
      }
    } : {}
  )
  policies = {
    for key, policy in length(var.policies) > 0 ? var.policies : local.compatibility_policies : key => policy
    if try(policy.enabled, true)
  }
}

resource "azuread_conditional_access_policy" "this" {
  for_each = local.policies

  display_name = each.value.display_name
  state        = try(each.value.state, var.policy_state)

  conditions {
    client_app_types    = try(each.value.client_app_types, ["all"])
    sign_in_risk_levels = try(each.value.sign_in_risk_levels, [])
    user_risk_levels    = try(each.value.user_risk_levels, [])

    applications {
      included_applications = try(each.value.included_applications, var.included_applications)
      excluded_applications = try(each.value.excluded_applications, null)
    }

    users {
      included_users  = try(each.value.included_users, var.included_users)
      excluded_users  = try(each.value.excluded_users, null)
      included_groups = try(each.value.included_groups, var.included_groups)
      excluded_groups = distinct(concat(var.break_glass_group_object_ids, try(each.value.excluded_groups, [])))
      included_roles  = try(each.value.included_roles, null)
      excluded_roles  = try(each.value.excluded_roles, null)
    }
  }

  grant_controls {
    operator          = try(each.value.grant_control_operator, "OR")
    built_in_controls = each.value.built_in_controls
  }

  dynamic "session_controls" {
    for_each = try([each.value.session_controls], [])
    content {
      application_enforced_restrictions_enabled = try(session_controls.value.application_enforced_restrictions_enabled, null)
      cloud_app_security_policy                 = try(session_controls.value.cloud_app_security_policy, null)
      persistent_browser_mode                   = try(session_controls.value.persistent_browser_mode, null)
      sign_in_frequency                         = try(session_controls.value.sign_in_frequency, null)
      sign_in_frequency_period                  = try(session_controls.value.sign_in_frequency_period, null)
    }
  }
}

moved {
  from = azuread_conditional_access_policy.require_mfa[0]
  to   = azuread_conditional_access_policy.this["require_mfa"]
}

moved {
  from = azuread_conditional_access_policy.require_compliant_device[0]
  to   = azuread_conditional_access_policy.this["require_compliant_device"]
}
