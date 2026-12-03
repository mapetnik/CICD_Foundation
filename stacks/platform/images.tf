locals {
  gallery_config  = try(local.config.compute_gallery, {})
  managed_gallery = try(local.gallery_config.enabled && local.gallery_config.name != "", false)
  image_definitions = {
    for key, image in local.config.image_definitions : key => image
    if local.managed_gallery && try(image.enabled, false)
  }
  shared_gallery = {
    for key, image in merge(try(local.gallery_config.images, {}), local.image_definitions) : key => image
    if try(local.gallery_config.enabled, false) && try(image.enabled, true)
  }
  publications = {
    for publication in flatten([
      for image, settings in local.shared_gallery : [
        for version in try(keys(settings.versions), []) : {
          key        = "${image}/${version}"
          version    = version
          image      = image
          definition = split("/", try(settings.definition_id, ""))
          settings   = settings.versions[version]
          location   = coalesce(try(settings.versions[version].location, null), try(local.gallery_config.location, null), try(local.config.global.location, null))
        } if coalesce(try(settings.versions[version].enabled, null), false)
      ]
    ]) : publication.key => publication
  }
}

resource "azurerm_resource_group" "gallery" {
  count    = local.managed_gallery ? 1 : 0
  name     = local.gallery_config.resource_group
  location = local.gallery_config.location
  tags     = merge(local.tags, try(local.gallery_config.tags, {}))
}

resource "azurerm_shared_image_gallery" "managed" {
  count               = local.managed_gallery ? 1 : 0
  name                = local.gallery_config.name
  resource_group_name = azurerm_resource_group.gallery[0].name
  location            = azurerm_resource_group.gallery[0].location
  description         = local.gallery_config.description
  tags                = merge(local.tags, try(local.gallery_config.tags, {}))

  lifecycle {
    precondition {
      condition     = local.gallery_config.sharing == "private"
      error_message = "The Foundation Gallery must use private sharing."
    }
  }
}

resource "azurerm_shared_image" "definition" {
  for_each               = local.image_definitions
  name                   = each.key
  gallery_name           = azurerm_shared_image_gallery.managed[0].name
  resource_group_name    = azurerm_resource_group.gallery[0].name
  location               = azurerm_shared_image_gallery.managed[0].location
  os_type                = each.value.os_type
  specialized            = each.value.os_state == "Specialized"
  hyper_v_generation     = each.value.hyper_v_generation
  trusted_launch_enabled = each.value.security_type == "TrustedLaunch"
  tags                   = merge(local.tags, try(local.gallery_config.tags, {}))

  identifier {
    publisher = each.value.identifier.publisher
    offer     = each.value.identifier.offer
    sku       = each.value.identifier.sku
  }
}

resource "azurerm_shared_image_version" "published" {
  for_each = local.publications

  name                = each.value.version
  resource_group_name = try(azurerm_shared_image.definition[each.value.image].resource_group_name, each.value.definition[4])
  gallery_name        = try(azurerm_shared_image.definition[each.value.image].gallery_name, each.value.definition[8])
  image_name          = try(azurerm_shared_image.definition[each.value.image].name, each.value.definition[10])
  location            = each.value.location
  managed_image_id    = each.value.settings.managed_image_id
  exclude_from_latest = try(each.value.settings.exclude_from_latest, false)
  tags                = merge(local.tags, try(each.value.settings.tags, {}))

  dynamic "target_region" {
    for_each = toset(try(each.value.settings.target_regions, [each.value.location]))
    content {
      name                   = target_region.value
      regional_replica_count = 1
      storage_account_type   = try(each.value.settings.replication_storage_sku, local.config.compute_gallery.replication_storage_sku, "Standard_LRS")
    }
  }
}

output "published_image_version_ids" {
  value = { for key, version in azurerm_shared_image_version.published : key => version.id }
}
