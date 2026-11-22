output "gallery_id" {
  description = "Resource ID of the Azure Compute Gallery."
  value       = azurerm_shared_image_gallery.this.id
}

output "gallery_name" {
  description = "Name of the Azure Compute Gallery."
  value       = azurerm_shared_image_gallery.this.name
}

output "resource_group_name" {
  description = "Resource group the gallery and its image definitions were created in."
  value       = var.resource_group_name
}

output "image_definition_ids" {
  description = "Map of image definition key -> azurerm_shared_image resource ID."
  value       = { for key, image in azurerm_shared_image.this : key => image.id }
}

output "image_definition_names" {
  description = "Map of image definition key -> image definition name."
  value       = { for key, image in azurerm_shared_image.this : key => image.name }
}
