# modules/platform/logging-key-vault
#
# Central Log Analytics workspace + shared Key Vault, extracted from the
# formerly-inline resources in the old 02-platform-core root module so
# stacks/02-platform-core can follow the same "every stack composes
# modules" discipline as the rest of the repo (see
# docs/module-implementation-guide.md). No behavioral change from the
# previous inline resources - this is a lift-and-shift into a reusable,
# tested module.
resource "azurerm_log_analytics_workspace" "central" {
  name                = var.log_analytics_workspace_name
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_analytics_retention_days

  tags = var.tags
}

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "shared" {
  name                = var.key_vault_name
  resource_group_name = var.resource_group_name
  location            = var.location
  tenant_id           = var.tenant_id
  sku_name            = "standard"

  # RBAC authorization (instead of legacy access policies) + soft-delete
  # with purge protection, per modern Azure Key Vault best practice. Role
  # assignments (e.g. "Key Vault Secrets Officer" for the platform team)
  # are managed outside this module, scoped to this vault's resource ID.
  rbac_authorization_enabled = true
  soft_delete_retention_days = 90
  purge_protection_enabled   = true

  network_acls {
    bypass         = "AzureServices"
    default_action = "Deny"
  }

  tags = var.tags
}
