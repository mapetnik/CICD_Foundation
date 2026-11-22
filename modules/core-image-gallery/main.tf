# Provisions an Azure Compute Gallery (formerly "Shared Image Gallery") and
# dynamically creates one azurerm_shared_image definition per entry in
# var.images (YAML-sourced, see environments/<environment>.yaml ->
# global.compute_gallery). Consumers such as modules/mw-avd reference a
# published version of one of these definitions by resolving
# azurerm_shared_image_version data sources against the definition IDs
# output below — publishing versions themselves is left to an
# image-build pipeline, not this module.
resource "azurerm_shared_image_gallery" "this" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  description         = var.description

  tags = var.tags
}

resource "azurerm_shared_image" "this" {
  for_each = var.images

  name                = each.key
  gallery_name        = azurerm_shared_image_gallery.this.name
  resource_group_name = var.resource_group_name
  location            = var.location

  os_type                = each.value.os_type
  hyper_v_generation     = each.value.hyperv_generation
  specialized            = each.value.specialized
  trusted_launch_enabled = each.value.trusted_launch_enabled
  description            = each.value.description

  identifier {
    publisher = each.value.identifier.publisher
    offer     = each.value.identifier.offer
    sku       = each.value.identifier.sku
  }

  tags = var.tags
}
