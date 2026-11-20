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
mock_provider "time" {}

run "assigns_yaml_configured_group_to_application_group" {
  command = apply

  variables {
    name_prefix                   = "avd-test-weu-pooled"
    resource_group_name           = "rg-workplace"
    resource_group_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace"
    location                      = "westeurope"
    friendly_name                 = "Example pooled desktop"
    description                   = "Test desktop host pool"
    registration_token_expiration = "2027-02-17T00:00:00Z"
    application_group_access = [
      {
        key                  = "desktop-users"
        group_object_id      = "11111111-2222-4333-8444-555555555555"
        role_definition_name = "Desktop Virtualization User"
      }
    ]
  }

  assert {
    condition     = azurerm_role_assignment.application_group_access["desktop-users"].scope == azurerm_virtual_desktop_application_group.desktop.id
    error_message = "The role assignment must be scoped to the generated Desktop application group."
  }

  assert {
    condition     = azurerm_role_assignment.application_group_access["desktop-users"].principal_id == "11111111-2222-4333-8444-555555555555" && azurerm_role_assignment.application_group_access["desktop-users"].role_definition_name == "Desktop Virtualization User"
    error_message = "The application-group role and Entra group object ID must come from the module input."
  }
}
