mock_resource "azurerm_storage_account" {
  defaults = {
    id   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001"
    name = "stprofiletest001"
  }
}
mock_resource "azurerm_storage_share" {
  defaults = {
    id            = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001/fileServices/default/shares/fslogix-profiles"
    rbac_scope_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-workplace/providers/Microsoft.Storage/storageAccounts/stprofiletest001/fileServices/default/fileshares/fslogix-profiles"
  }
}
