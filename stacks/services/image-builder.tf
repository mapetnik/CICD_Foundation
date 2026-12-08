locals {
  image_builder_definitions = merge(try(local.config.compute_gallery.images, {}), local.config.image_definitions)
  image_builders = {
    for name, image in local.image_builder_definitions : name => image
    if try(image.image_builder.enabled, false) == true
  }
  image_builder_subnet_parts = {
    for name, image in local.image_builders : name => split(".", try(image.image_builder.subnet_ref, ""))
  }
  image_builder_networks = try(merge(
    try(data.terraform_remote_state.runner_network[0].outputs.external_runner_spokes, {}),
    data.terraform_remote_state.runner_network[0].outputs.networks
  ), {})
  image_builder_network = {
    for name, parts in local.image_builder_subnet_parts : name => try(local.image_builder_networks[join(".", slice(parts, 0, 3))], null)
  }
  image_builder_subnets = {
    for name, parts in local.image_builder_subnet_parts : name => try(local.image_builder_network[name].subnet_ids[parts[3]], null)
  }
  image_builder_destinations = {
    for name, image in local.image_builders : name => try(
    data.terraform_remote_state.platform[0].outputs.managed_image_definition_ids[name], image.definition_id, null)
  }
  image_builder_sources = {
    for name, image in local.image_builders : name => try(image.image_builder.source.type, "") == "Gallery" ? try(
    "/subscriptions/${coalesce(try(image.image_builder.source.subscription_id, null), local.config.global.subscription_id)}/resourceGroups/${image.image_builder.source.resource_group}/providers/Microsoft.Compute/galleries/${image.image_builder.source.gallery}/images/${image.image_builder.source.image}/versions/${image.image_builder.source.version}", null) : null
  }
  image_builder_vnets = { for name, network in local.image_builder_network : name => network.virtual_network_id if network != null }
  image_builder_gallery_read_scopes = merge([for name, image in local.image_builders : {
    for scope in distinct([for id in compact([local.image_builder_sources[name], local.image_builder_destinations[name]]) :
    regex("(?i)^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft[.]Compute/galleries/[^/]+", id)]) :
    "${name}/${scope}" => {
      name  = name
      scope = scope
    }
  }]...)
  image_builder_subscription = "/subscriptions/${local.config.global.subscription_id}"
}

resource "terraform_data" "image_builder_contract" {
  for_each = local.image_builders
  lifecycle {
    precondition {
      condition = try(local.config.compute_gallery.enabled == true && try(each.value.enabled, true) == true &&
        can(regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$", each.key)) &&
        length("${each.key}-${var.environment}-image-builder") <= 64 &&
        local.image_builder_destinations[each.key] != null && length(local.image_builder_subnet_parts[each.key]) == 4 &&
        lower(split("/", local.image_builder_destinations[each.key])[2]) == lower(local.config.global.subscription_id) &&
        contains(["spokes", "hubs"], local.image_builder_subnet_parts[each.key][0]) && local.image_builder_subnets[each.key] != null &&
        local.image_builder_subnet_parts[each.key][1] == coalesce(try(each.value.image_builder.location, null), try(local.config.compute_gallery.location, null), local.location) &&
        length(trimspace(each.value.image_builder.vm_size)) > 0 && each.value.image_builder.os_disk_size_gb >= 30 &&
        each.value.image_builder.timeout_minutes >= 30 && each.value.image_builder.timeout_minutes <= 960 &&
        length(each.value.image_builder.target_regions) > 0 &&
        length(distinct(each.value.image_builder.target_regions)) == length(each.value.image_builder.target_regions) &&
        alltrue([for region in each.value.image_builder.target_regions : can(regex("^[a-z][a-z0-9]+$", region))]) &&
      contains(each.value.image_builder.target_regions, coalesce(try(local.config.compute_gallery.location, null), try(each.value.image_builder.location, null), local.location)), false)
      error_message = "An enabled image build needs a local gallery definition, a subnet in the build region, VM size, disk, timeout and gallery replication region."
    }
    precondition {
      condition = try(lower(each.value.image_builder.source.version) != "latest" && !strcontains(each.value.image_builder.source.version, "__") && (each.value.image_builder.source.type == "Marketplace" ?
        alltrue([for field in ["publisher", "offer", "sku", "version"] : length(trimspace(each.value.image_builder.source[field])) > 0]) :
        each.value.image_builder.source.type == "Gallery" && local.image_builder_sources[each.key] != null &&
        lower(coalesce(try(each.value.image_builder.source.subscription_id, null), local.config.global.subscription_id)) == lower(local.config.global.subscription_id) &&
      alltrue([for field in ["resource_group", "gallery", "image", "version"] : length(trimspace(each.value.image_builder.source[field])) > 0 && !strcontains(each.value.image_builder.source[field], "__")])), false)
      error_message = "An image build needs a complete Marketplace or same-subscription Gallery source."
    }
    precondition {
      condition = try(alltrue([for step in each.value.image_builder.customizations :
        contains(["Shell", "PowerShell"], step.type) && length(trimspace(step.name)) > 0 &&
        length(step.inline) > 0 && alltrue([for line in step.inline : length(trimspace(line)) > 0])]) &&
        length(distinct([for step in each.value.image_builder.customizations : step.name])) == length(each.value.image_builder.customizations) &&
        (!try(each.value.image_builder.windows_update.enabled, false) || (try(each.value.os_type, null) == "Windows" &&
        !contains([for step in each.value.image_builder.customizations : step.name], "windows-update"))) &&
      contains(["Latest", "Source"], each.value.image_builder.versioning.scheme), false)
      error_message = "Customizations require unique names and ordered inline Shell or PowerShell commands; versioning must be Latest or Source."
    }
  }
}

resource "azurerm_user_assigned_identity" "image_builder" {
  for_each            = local.image_builders
  name                = "${local.company}-${var.environment}-${each.key}-image-builder"
  location            = coalesce(try(each.value.image_builder.location, null), try(local.config.compute_gallery.location, null), local.location)
  resource_group_name = split("/", local.image_builder_destinations[each.key])[4]
  tags                = local.tags
}

data "azurerm_role_definition" "image_builder_gallery" {
  count = length(local.image_builders) > 0 ? 1 : 0
  name  = "${local.company}-${var.environment}-image-builder-gallery"
  scope = local.image_builder_subscription
}

data "azurerm_role_definition" "image_builder_network" {
  count = length(local.image_builders) > 0 ? 1 : 0
  name  = "${local.company}-${var.environment}-image-builder-network"
  scope = local.image_builder_subscription
}

data "azurerm_role_definition" "image_builder_source" {
  count = length(local.image_builders) > 0 ? 1 : 0
  name  = "${local.company}-${var.environment}-image-builder-gallery-reader"
  scope = local.image_builder_subscription
}

# Detach the prior Services-owned definitions without deleting the live roles.
# Bootstrap now owns provisioning and retains each Azure role definition ID.
removed {
  from = azurerm_role_definition.image_builder_gallery
  lifecycle { destroy = false }
}

removed {
  from = azurerm_role_definition.image_builder_network
  lifecycle { destroy = false }
}

removed {
  from = azurerm_role_definition.image_builder_source
  lifecycle { destroy = false }
}

resource "azurerm_role_assignment" "image_builder_gallery" {
  for_each           = local.image_builders
  scope              = local.image_builder_destinations[each.key]
  role_definition_id = data.azurerm_role_definition.image_builder_gallery[0].id
  principal_id       = azurerm_user_assigned_identity.image_builder[each.key].principal_id
}

resource "azurerm_role_assignment" "image_builder_network" {
  for_each           = local.image_builder_vnets
  scope              = each.value
  role_definition_id = data.azurerm_role_definition.image_builder_network[0].id
  principal_id       = azurerm_user_assigned_identity.image_builder[each.key].principal_id
}

resource "azurerm_role_assignment" "image_builder_source" {
  for_each           = local.image_builder_gallery_read_scopes
  scope              = each.value.scope
  role_definition_id = data.azurerm_role_definition.image_builder_source[0].id
  principal_id       = azurerm_user_assigned_identity.image_builder[each.value.name].principal_id
}

resource "azurerm_resource_group_template_deployment" "image_builder" {
  for_each            = local.image_builders
  name                = "${each.key}-${var.environment}-image-builder"
  resource_group_name = split("/", local.image_builder_destinations[each.key])[4]
  deployment_mode     = "Incremental"
  template_content = jsonencode({
    "$schema"      = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"
    contentVersion = "1.0.0.0"
    resources = [{
      type       = "Microsoft.VirtualMachineImages/imageTemplates"
      apiVersion = local.tenant.technical.arm_api.image_templates
      name       = "${each.key}-${var.environment}-image-builder"
      location   = coalesce(try(each.value.image_builder.location, null), try(local.config.compute_gallery.location, null), local.location)
      identity   = { type = "UserAssigned", userAssignedIdentities = { (azurerm_user_assigned_identity.image_builder[each.key].id) = {} } }
      tags       = merge(local.tags, { "foundation-image-builder-configuration-sha256" = sha256(jsonencode(each.value.image_builder)) })
      properties = {
        autoRun               = { state = "Disabled" }
        buildTimeoutInMinutes = each.value.image_builder.timeout_minutes
        vmProfile = { vmSize = each.value.image_builder.vm_size, osDiskSizeGB = each.value.image_builder.os_disk_size_gb,
        vnetConfig = { subnetId = local.image_builder_subnets[each.key] } }
        source = jsondecode(each.value.image_builder.source.type == "Marketplace" ? jsonencode({
          type = "PlatformImage", publisher = try(each.value.image_builder.source.publisher, null), offer = try(each.value.image_builder.source.offer, null),
          sku  = try(each.value.image_builder.source.sku, null), version = each.value.image_builder.source.version
        }) : jsonencode({ type = "SharedImageVersion", imageVersionId = local.image_builder_sources[each.key] }))
        customize = concat([for step in each.value.image_builder.customizations : { type = step.type, name = step.name, inline = step.inline }],
          try(each.value.image_builder.windows_update.enabled, false) ? [{ type = "WindowsUpdate", name = "windows-update",
            searchCriteria                                                      = try(each.value.image_builder.windows_update.search_criteria, "IsInstalled=0"),
        filters = try(each.value.image_builder.windows_update.filters, []), updateLimit = try(each.value.image_builder.windows_update.update_limit, 1000) }] : [])
        distribute = [{ type = "SharedImage", galleryImageId = local.image_builder_destinations[each.key], runOutputName = "gallery",
          targetRegions = [for region in each.value.image_builder.target_regions : { name = region, replicaCount = 1, storageAccountType = "Standard_LRS" }],
        versioning = each.value.image_builder.versioning }]
      }
    }]
  })
  depends_on = [terraform_data.image_builder_contract, azurerm_role_assignment.image_builder_gallery, azurerm_role_assignment.image_builder_network, azurerm_role_assignment.image_builder_source]
  tags       = local.tags
}

output "image_builder_targets" {
  description = "Approved Image Builder templates and their Gallery distribution targets."
  value = {
    for name, image in local.image_builders : name => {
      template_id      = "/subscriptions/${local.config.global.subscription_id}/resourceGroups/${split("/", local.image_builder_destinations[name])[4]}/providers/Microsoft.VirtualMachineImages/imageTemplates/${name}-${var.environment}-image-builder"
      gallery_image_id = local.image_builder_destinations[name]
      location         = coalesce(try(image.image_builder.location, null), try(local.config.compute_gallery.location, null), local.location)
    }
  }
  depends_on = [azurerm_resource_group_template_deployment.image_builder]
}
