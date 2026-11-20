mock_provider "null" {}
mock_provider "local" {}

run "uses_selected_tenant_templates" {
  command = plan

  variables {
    environment = "tenant"
  }

  assert {
    condition     = local.is_enabled ? toset(module.intune[0].applied_templates) == toset(local.config.stacks.tenant_intune_mgmt.enabled_templates) : length(module.intune) == 0
    error_message = "Enabled Intune templates must come from the selected tenant configuration."
  }
}
