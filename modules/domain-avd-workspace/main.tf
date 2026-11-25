terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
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
variable "friendly_name" { type = string }
variable "appgroup_ids" { type = map(string) }
variable "tags" { type = map(string) }

resource "azurerm_virtual_desktop_workspace" "this" {
  name                = "vdws-${var.company}-${var.environment}-${var.region_code}-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.region
  friendly_name       = var.friendly_name
  description         = var.friendly_name
  tags                = var.tags
}

resource "azurerm_virtual_desktop_workspace_application_group_association" "this" {
  for_each = var.appgroup_ids

  workspace_id         = azurerm_virtual_desktop_workspace.this.id
  application_group_id = each.value
}

output "id" {
  value = azurerm_virtual_desktop_workspace.this.id
}
