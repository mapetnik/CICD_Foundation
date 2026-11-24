mock_data "azurerm_key_vault_secret" {
  defaults = { value = "mock-domain-password" }
}
mock_resource "azurerm_network_interface" {
  defaults = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.Network/networkInterfaces/nic"
  }
}
mock_resource "azurerm_windows_virtual_machine" {
  defaults = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/test/providers/Microsoft.Compute/virtualMachines/vm"
  }
}
