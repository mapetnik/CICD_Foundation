# Company-standard Zero Trust Conditional Access baseline: requires MFA for
# all users/apps, and requires a compliant device (enrolled + passing
# Intune compliance policies from stacks/01-tenant-intune-mgmt) for access to
# cloud apps. Both policies exclude a break-glass emergency-access group by
# object ID — Microsoft's documented safeguard against a misconfigured CA
# policy locking out every admin account.
resource "azuread_conditional_access_policy" "require_mfa" {
  count = var.enable_require_mfa ? 1 : 0

  display_name = "CA001 - Require MFA for all users"
  state        = var.policy_state

  conditions {
    client_app_types    = ["all"]
    sign_in_risk_levels = []
    user_risk_levels    = []

    applications {
      included_applications = var.included_applications
    }

    users {
      included_users  = ["All"]
      excluded_groups = var.break_glass_group_object_ids
    }
  }

  grant_controls {
    operator          = "OR"
    built_in_controls = ["mfa"]
  }
}

resource "azuread_conditional_access_policy" "require_compliant_device" {
  count = var.enable_require_compliant_device ? 1 : 0

  display_name = "CA002 - Require compliant device for cloud apps"
  state        = var.policy_state

  conditions {
    client_app_types    = ["all"]
    sign_in_risk_levels = []
    user_risk_levels    = []

    applications {
      included_applications = var.included_applications
    }

    users {
      included_users  = ["All"]
      excluded_groups = var.break_glass_group_object_ids
    }
  }

  grant_controls {
    operator          = "OR"
    built_in_controls = ["compliantDevice"]
  }
}
