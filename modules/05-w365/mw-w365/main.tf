# Bundles the Azure-side resources a Windows 365 Cloud PC workload needs
# beyond the Cloud PC provisioning itself (which is managed via Microsoft
# Intune/Graph, outside Azure Resource Manager scope):
#   - Premium Azure Files storage for FSLogix profile containers
#   - RBAC so Cloud PC users (via an Entra ID group) can mount their profile
#
# The virtual network/subnet used for network integration with Cloud PCs is
# expected to come from the network-boundary module in the hub project.
resource "azurerm_storage_account" "fslogix" {
  name                = var.fslogix_storage_account_name
  resource_group_name = var.resource_group_name
  location            = var.location

  account_tier             = "Premium"
  account_replication_type = "LRS"
  account_kind             = "FileStorage"

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  public_network_access_enabled   = !var.network_access_restricted
  allow_nested_items_to_be_public = false

  dynamic "network_rules" {
    for_each = var.network_access_restricted ? [1] : []
    content {
      default_action             = "Deny"
      virtual_network_subnet_ids = var.subnet_id != null ? [var.subnet_id] : []
      bypass                     = ["AzureServices"]
    }
  }

  tags = var.tags
}

resource "azurerm_storage_share" "fslogix_profiles" {
  name               = "fslogix-profiles"
  storage_account_id = azurerm_storage_account.fslogix.id
  quota              = var.fslogix_share_quota_gb
  enabled_protocol   = "SMB"
}

# Grants Cloud PC users SMB (mount) access to their profile share.
resource "azurerm_role_assignment" "fslogix_smb_access" {
  count = var.cloud_pc_user_group_object_id != null ? 1 : 0

  scope                = azurerm_storage_account.fslogix.id
  role_definition_name = "Storage File Data SMB Share Contributor"
  principal_id         = var.cloud_pc_user_group_object_id
}
