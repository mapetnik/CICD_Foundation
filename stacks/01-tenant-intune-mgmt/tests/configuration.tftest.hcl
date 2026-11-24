mock_provider "null" {}
mock_provider "local" {}
mock_provider "msgraph" {}

run "uses_selected_tenant_templates" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = local.is_enabled ? toset(module.intune[0].applied_templates) == toset(local.config.stacks.tenant_intune_mgmt.enabled_templates) : length(module.intune) == 0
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
