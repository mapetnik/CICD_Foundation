locals {
  shared_gallery = {
    for key, image in try(local.config.compute_gallery.images, {}) : key => image
    if try(local.config.compute_gallery.enabled, false) && try(image.enabled, true)
  }
  publications = {
    for publication in flatten([
      for image, settings in local.shared_gallery : [
        for version in try(keys(settings.versions), []) : {
          key        = "${image}/${version}"
          version    = version
          definition = split("/", settings.definition_id)
          settings   = settings.versions[version]
          location   = coalesce(try(settings.versions[version].location, null), try(local.config.global.location, null))
        } if coalesce(try(settings.versions[version].enabled, null), false)
      ]
    ]) : publication.key => publication
  }
}

resource "azurerm_shared_image_version" "published" {
  for_each = local.publications

  name                = each.value.version
  resource_group_name = each.value.definition[4]
  gallery_name        = each.value.definition[8]
  image_name          = each.value.definition[10]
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
