locals {
  image_sources = {
    for key, pool in local.hostpools :
    key => merge({ version = "latest" }, try(pool.settings.session_hosts.image_source, pool.settings.image_source))
    if try(pool.settings.session_hosts.image_source, pool.settings.image_source, null) != null
  }
  shared_gallery = {
    for key, image in try(local.config.compute_gallery.images, {}) : key => image
    if try(local.config.compute_gallery.enabled, false) && try(image.enabled, true)
  }
  managed_gallery = {
    for key, image in local.config.image_definitions : key => merge(image, {
      definition_id = "/subscriptions/${local.config.global.subscription_id}/resourceGroups/${local.config.compute_gallery.resource_group}/providers/Microsoft.Compute/galleries/${local.config.compute_gallery.name}/images/${key}"
    }) if try(local.config.compute_gallery.enabled && image.enabled, false)
  }
  legacy_gallery = {
    for key, image in try(local.config.avd.gallery_images, {}) : key => image
    if !contains(keys(local.shared_gallery), key) && !contains(keys(local.managed_gallery), key)
  }
  gallery = merge(local.legacy_gallery, local.shared_gallery, local.managed_gallery)
  gallery_sources = {
    for key, source in local.image_sources : key => {
      definition      = try(local.gallery[source.gallery_image_key].definition_id, "")
      version         = source.version
      publication_key = "${source.gallery_image_key}/${source.version}"
    } if try(source.type == "gallery" && source.gallery_image_key != null, false) && local.session_host_counts[key] > 0
  }
  publications = {
    for publication in flatten([
      for image, settings in local.legacy_gallery : [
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

data "azurerm_shared_image_version" "selected" {
  for_each = { for key, source in local.gallery_sources : key => source if !contains(keys(local.publications), source.publication_key) && can(regex("(?i)^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft.Compute/galleries/[^/]+/images/[^/]+$", source.definition)) }

  name                    = each.value.version
  resource_group_name     = split("/", each.value.definition)[4]
  gallery_name            = split("/", each.value.definition)[8]
  image_name              = split("/", each.value.definition)[10]
  sort_versions_by_semver = true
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

  # Protect historical publications until their state ownership is reconciled.
  lifecycle {
    prevent_destroy = true
  }

  dynamic "target_region" {
    for_each = toset(try(each.value.settings.target_regions, [each.value.location]))
    content {
      name                   = target_region.value
      regional_replica_count = 1
      storage_account_type   = try(each.value.settings.replication_storage_sku, local.config.compute_gallery.replication_storage_sku, "Standard_LRS")
    }
  }
}
