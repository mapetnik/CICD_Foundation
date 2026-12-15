terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
}

variable "name" { type = string }
variable "region" { type = string }
variable "company" { type = string }
variable "region_code" { type = string }
variable "environment" {
  type    = string
  default = "prod"
}
variable "resource_group_name" { type = string }
variable "host_pool_id" { type = string }
variable "settings" {
  type = object({
    type                 = string
    friendly_name        = string
    description          = optional(string)
    assigned_group_ids   = optional(set(string), [])
    assigned_group_names = optional(list(string), [])
    application_group_access = optional(list(object({
      key                  = string
      group_object_id      = optional(string)
      group_name           = optional(string)
      role_definition_name = string
    })), [])
  })
}
variable "tags" { type = map(string) }

resource "azurerm_virtual_desktop_application_group" "this" {
  name                = "vdag-${var.company}-${var.environment}-${var.region_code}-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.region
  host_pool_id        = var.host_pool_id
  type                = var.settings.type
  friendly_name       = var.settings.friendly_name
  description         = coalesce(var.settings.description, var.settings.friendly_name)
  tags                = var.tags
}

resource "azurerm_role_assignment" "access" {
  for_each = { for assignment in var.settings.application_group_access : assignment.key => assignment }

  scope                = azurerm_virtual_desktop_application_group.this.id
  role_definition_name = each.value.role_definition_name
  principal_id         = each.value.group_object_id
  principal_type       = "Group"
}

resource "azurerm_role_assignment" "assigned_groups" {
  for_each = setsubtract(var.settings.assigned_group_ids, toset([
    for assignment in var.settings.application_group_access : assignment.group_object_id
    if assignment.role_definition_name == "Desktop Virtualization User"
  ]))
  scope                = azurerm_virtual_desktop_application_group.this.id
  role_definition_name = "Desktop Virtualization User"
  principal_id         = each.value
  principal_type       = "Group"
}

output "id" {
  value = azurerm_virtual_desktop_application_group.this.id
}
