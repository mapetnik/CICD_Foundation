variables {
  environment = "prod"
}

mock_provider "azurerm" {}

run "platform_is_opt_in" {
  command = plan
  variables {
    environment = "test"
  }
  assert {
    condition     = length(azurerm_resource_group.platform) == 0 && length(module.governance) == 0 && length(module.operations) == 0 && length(azurerm_pim_eligible_role_assignment.this) == 0 && length(azurerm_pim_active_role_assignment.this) == 0 && length(azurerm_role_management_policy.this) == 0
    error_message = "The default platform operations template must be inert."
  }
}

run "resolves_multiple_azure_pim_assignments" {
  command = plan
  variables {
    environment = "test"
    resolved_scope_json = jsonencode({
      global = {
        environment     = "test"
        tenant_id       = "00000000-0000-0000-0000-000000000001"
        subscription_id = "00000000-0000-0000-0000-000000000002"
        company_code    = "fixture"
        location        = "westeurope"
        tags            = { cost_center = "fixture", environment = "test", owner = "fixture@example.org" }
      }
      platform_ops = {
        enabled = false
        governance = { pim = {
          enabled                = true
          license_verified       = true
          authorization_verified = true
          assignments = {
            reader = {
              assignment_kind    = "eligible"
              scope              = "/subscriptions/00000000-0000-0000-0000-000000000002"
              role_definition_id = "/subscriptions/00000000-0000-0000-0000-000000000002/providers/Microsoft.Authorization/roleDefinitions/00000000-0000-0000-0000-000000000003"
              principal_id       = "00000000-0000-0000-0000-000000000004"
              justification      = "Approved reader access"
              schedule           = { duration_days = 30 }
            }
            contributor = {
              assignment_kind    = "active"
              scope              = "/subscriptions/00000000-0000-0000-0000-000000000002"
              role_definition_id = "/subscriptions/00000000-0000-0000-0000-000000000002/providers/Microsoft.Authorization/roleDefinitions/00000000-0000-0000-0000-000000000005"
              principal_id       = "00000000-0000-0000-0000-000000000006"
              justification      = "Time-limited operator access"
              schedule           = { duration_hours = 8 }
            }
          }
          policies = {
            reader = {
              scope              = "/subscriptions/00000000-0000-0000-0000-000000000002"
              role_definition_id = "/subscriptions/00000000-0000-0000-0000-000000000002/providers/Microsoft.Authorization/roleDefinitions/00000000-0000-0000-0000-000000000003"
              activation = {
                maximum_duration      = "PT4H"
                require_approval      = true
                require_justification = true
                require_ticket_info   = true
                require_mfa           = true
                approvers             = [{ object_id = "00000000-0000-0000-0000-000000000020", type = "User" }]
              }
              active_assignment   = { expiration_required = true, expire_after = "P90D" }
              eligible_assignment = { expiration_required = true, expire_after = "P30D" }
              notifications = {
                active_assignments = {
                  admin = { default_recipients = true, level = "Critical" }
                }
                eligible_activations = {
                  approver = { default_recipients = true, level = "All" }
                }
                eligible_assignments = {
                  assignee = { default_recipients = true, level = "All" }
                }
              }
            }
          }
        } }
      }
    })
  }

  assert {
    condition = (length(azurerm_pim_eligible_role_assignment.this) == 1 &&
      length(azurerm_pim_active_role_assignment.this) == 1 &&
    length(azurerm_role_management_policy.this) == 1)
    error_message = "Eligible and active Azure PIM assignments must be managed independently."
  }
}

run "logging_and_defender_opt_in_independently" {
  command = plan
  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-ops.yaml"
  }
  assert {
    condition     = length(module.logging) == 1 && length(module.governance) == 1 && length(module.operations) == 0
    error_message = "Only the selected platform capabilities should be planned."
  }
}

run "uses_configured_platform_names_and_budget" {
  command = plan
  variables {
    environment = "test"
    resolved_scope_json = jsonencode({
      global = {
        environment     = "test"
        tenant_id       = "00000000-0000-0000-0000-000000000001"
        subscription_id = "00000000-0000-0000-0000-000000000002"
        company_code    = "fixture"
        location        = "westeurope"
        tags            = {}
        platform_management = {
          budgets = {
            enabled        = true
            name           = "configured-budget"
            amount         = 750
            thresholds     = [75]
            time_grain     = "Annually"
            operator       = "GreaterThan"
            threshold_type = "Forecasted"
          }
        }
        contacts = { budget_alert_emails = ["cost-alerts@example.org"] }
      }
      platform_ops = {
        enabled = true
        logging = {
          enabled        = true
          workspace_name = "configured-workspace"
          key_vault_name = "configured-vault"
          retention_days = 120
        }
        operations = { enabled = false }
        governance = {}
      }
    })
  }

  assert {
    condition = (
      module.logging[0].log_analytics_workspace_name == "configured-workspace" &&
      azurerm_consumption_budget_subscription.monthly[0].name == "configured-budget" &&
      azurerm_consumption_budget_subscription.monthly[0].time_grain == "Annually"
    )
    error_message = "Platform names, lock, and budget controls must come from resolved YAML."
  }
}

run "subscription_budget_defaults_work_without_platform_addons" {
  command = plan

  variables {
    environment = "test"
    config_path = "../../tests/fixtures/platform-budget.yaml"
  }

  assert {
    condition     = azurerm_consumption_budget_subscription.monthly[0].amount == 500 && azurerm_consumption_budget_subscription.monthly[0].time_grain == "Monthly"
    error_message = "The enabled budget must default to 500 monthly."
  }

  assert {
    condition = toset([
      for alert in azurerm_consumption_budget_subscription.monthly[0].notification : alert.threshold
      ]) == toset([80, 100]) && alltrue([
      for alert in azurerm_consumption_budget_subscription.monthly[0].notification : contains(alert.contact_emails, "cost-alerts@example.org")
    ])
    error_message = "Both default thresholds must notify the configured mailbox."
  }

  assert {
    condition     = length(azurerm_resource_group.platform) == 0
    error_message = "A subscription budget must not provision optional platform infrastructure."
  }
}

run "platform_ops_owns_shared_image_publication" {
  command = plan

  variables {
    config_path = "../../tests/fixtures/platform-shared-images.yaml"
  }

  assert {
    condition     = azurerm_shared_image_version.published["office-worker/1.0.2"].name == "1.0.2" && azurerm_shared_image_version.published["office-worker/1.0.2"].exclude_from_latest
    error_message = "Platform Ops must own the shared Gallery publication."
  }
}

run "managed_gallery_publishes_version_without_external_definition_id" {
  command = plan
  variables {
    environment = "prod"
    config_path = "../../tests/fixtures/platform-managed-gallery.yaml"
  }
  assert {
    condition = (
      azurerm_shared_image_gallery.managed[0].name == "caf_prod_images" &&
      azurerm_shared_image.definition["office-worker"].trusted_launch_enabled &&
      azurerm_shared_image_version.published["office-worker/1.0.2"].image_name == "office-worker" &&
      azurerm_shared_image_version.published["office-worker/1.0.2"].gallery_name == "caf_prod_images"
    )
    error_message = "The managed hierarchy must publish directly to the new Gallery image definition."
  }
}
