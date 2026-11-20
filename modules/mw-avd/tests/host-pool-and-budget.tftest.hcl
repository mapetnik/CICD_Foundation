mock_provider "azurerm" {
  mock_resource "azurerm_virtual_desktop_host_pool" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.DesktopVirtualization/hostPools/example"
    }
  }
  mock_resource "azurerm_virtual_desktop_application_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.DesktopVirtualization/applicationGroups/example"
    }
  }
  mock_resource "azurerm_virtual_desktop_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.DesktopVirtualization/workspaces/example"
    }
  }
}
mock_provider "random" {}

mock_provider "time" {
  mock_resource "time_static" {
    defaults = {
      rfc3339 = "2026-11-20T14:00:00Z"
    }
  }
}

run "leaves_budget_unconfigured" {
  command = plan

  variables {
    name_prefix                   = "avd-test-weu-pooled"
    resource_group_name           = "rg-workplace"
    resource_group_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace"
    location                      = "westeurope"
    friendly_name                 = "Example pooled desktop"
    description                   = "Test desktop host pool"
    registration_token_expiration = "2027-02-17T00:00:00Z"
    max_sessions_per_host         = 12
    tags                          = { avd_host_pool = "pooled" }
    budget                        = null
  }

  assert {
    condition     = length(azurerm_consumption_budget_resource_group.this) == 0 && length(time_static.budget_start) == 0
    error_message = "A null YAML budget limit must not create a budget or a budget start date."
  }

  assert {
    condition     = azurerm_virtual_desktop_host_pool.this.maximum_sessions_allowed == 12
    error_message = "The maximum session count must come from the host-pool input."
  }
}

run "creates_yaml_configured_monthly_budget" {
  command = apply

  override_resource {
    target = time_static.budget_start["configured"]
    values = {
      rfc3339 = "2026-11-20T14:00:00Z"
    }
  }

  variables {
    name_prefix                   = "avd-test-weu-pooled"
    resource_group_name           = "rg-workplace"
    resource_group_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace"
    location                      = "westeurope"
    friendly_name                 = "Example pooled desktop"
    description                   = "Test desktop host pool"
    registration_token_expiration = "2027-02-17T00:00:00Z"
    tags                          = { avd_host_pool = "pooled" }
    budget = {
      amount         = 1250
      time_grain     = "Monthly"
      tag_name       = "avd_host_pool"
      tag_value      = "pooled"
      contact_emails = ["platform-team@example.invalid"]
      notifications = [
        {
          threshold      = 80
          threshold_type = "Actual"
          operator       = "GreaterThan"
        }
      ]
    }
  }

  assert {
    condition     = azurerm_consumption_budget_resource_group.this["configured"].amount == 1250
    error_message = "The budget amount must come from the environment configuration."
  }

  assert {
    condition     = toset(one(azurerm_consumption_budget_resource_group.this["configured"].filter[0].tag).values) == toset(["pooled"])
    error_message = "The budget must filter costs by the host pool's YAML tag."
  }

  assert {
    condition     = can(regex("^[0-9]{4}-[0-9]{2}-01T00:00:00Z$", azurerm_consumption_budget_resource_group.this["configured"].time_period[0].start_date))
    error_message = "The budget start date must be the first day of the month when its stable timestamp is created."
  }

  assert {
    condition     = toset(one(azurerm_consumption_budget_resource_group.this["configured"].notification).contact_emails) == toset(["platform-team@example.invalid"])
    error_message = "Budget alert recipients must come from the environment configuration."
  }
}
