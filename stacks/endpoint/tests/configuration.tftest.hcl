mock_provider "null" {}
mock_provider "local" {}
mock_provider "msgraph" {}
mock_provider "azuread" {}

run "uses_selected_tenant_templates" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = local.is_enabled ? toset(module.intune[0].applied_templates) == toset(local.config.stacks.endpoint.enabled_templates) : length(module.intune) == 0
    error_message = "Enabled Intune templates must come from the selected tenant configuration."
  }
  assert {
    condition     = length(msgraph_resource_action.host_assignments) == 0
    error_message = "Dormant baseline profiles must not write assignments."
  }
}

run "assigns_existing_host_profile_with_exclusion" {
  command = plan
  variables {
    environment = "tenant"
    config_path = "../../tests/fixtures/intune-host-configuration.yaml"
  }
  assert {
    condition = (msgraph_resource_action.host_assignments["host-security"].api_version == "beta" &&
      strcontains(msgraph_resource_action.host_assignments["host-security"].resource_url, "/configurationPolicies/") &&
    length(msgraph_resource_action.host_assignments["host-security"].body.assignments) == 2)
    error_message = "Host configuration must assign an existing tenant profile with both targets."
  }
  assert {
    condition = (toset(keys(msgraph_resource.host_profile)) == toset(["windows-session"]) &&
      msgraph_resource.host_profile["windows-session"].body.name == "Cloud PC 26H2 - Session" &&
    length(msgraph_resource.host_profile["windows-session"].body.settings) == 1)
    error_message = "Profile name creates a Settings Catalog profile only when there is no existing ID."
  }
}

run "creates_and_assigns_native_intune_templates" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { endpoint = {
        enabled                        = true
        enabled_templates              = ["compliance-w11", "update-ring-w365"]
        w365_update_ring_deferral_days = 14
        template_assignments = {
          compliance-w11 = {
            assignment_group_names = ["Managed Windows Devices"]
          }
        }

        host_configuration = { enabled = false, profiles = {} }
      } }
    })
  }

  assert {
    condition = (
      toset(module.intune[0].applied_templates) == toset(["compliance-w11", "update-ring-w365"]) &&
      toset(module.intune[0].assigned_templates) == toset(["compliance-w11", "update-ring-w365"]) &&
      toset(module.intune[0].empty_assignment_templates) == toset(["update-ring-w365"]) &&
      length(module.intune[0].policy_ids) == 2
    )
    error_message = "Enabled templates must be idempotent Graph resources and selected groups must receive native assignments."
  }
}

run "creates_independent_template_instances_from_yaml" {
  command = plan
  variables {
    environment = "tenant"
    resolved_scope_json = jsonencode({
      global = { environment = "tenant" }
      stacks = { endpoint = {
        enabled                        = true
        enabled_templates              = []
        w365_update_ring_deferral_days = 14
        template_instances = {
          compliance-primary = {
            template = "compliance-w11"
          }
          compliance-secondary = {
            template = "compliance-w11"
          }
        }
        template_assignments = {}
        host_configuration   = { enabled = false, profiles = {} }
      } }
    })
  }

  assert {
    condition = (
      toset(module.intune[0].applied_templates) == toset(["compliance-primary", "compliance-secondary"]) &&
      length(module.intune[0].policy_ids) == 2
    )
    error_message = "Stable-keyed template instances must be independently discoverable from YAML."
  }
}

