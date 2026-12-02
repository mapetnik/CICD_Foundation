# --- Built-in policy guardrails (allowed locations / VM SKUs) --------------
#
# Looked up by display_name rather than hardcoded GUIDs: Azure's built-in
# policy definitions are global (not customer-managed), so resolving them
# by name keeps this module working across tenants/clouds without a
# maintained ID lookup table. Complements modules/gov-policy-guardrails,
# which handles *custom* policy definitions instead.
data "azurerm_policy_definition" "allowed_locations" {
  count = var.builtin_guardrails.enabled && length(var.builtin_guardrails.allowed_locations) > 0 ? 1 : 0

  display_name = "Allowed locations"
}

resource "azurerm_management_group_policy_assignment" "allowed_locations" {
  count = var.builtin_guardrails.enabled && length(var.builtin_guardrails.allowed_locations) > 0 ? 1 : 0

  name                 = "allowed-locations"
  display_name         = "Allowed locations"
  management_group_id  = var.management_group_id
  policy_definition_id = data.azurerm_policy_definition.allowed_locations[0].id
  enforce              = var.enforce

  parameters = jsonencode({
    listOfAllowedLocations = {
      value = var.builtin_guardrails.allowed_locations
    }
  })
}

data "azurerm_policy_definition" "allowed_vm_skus" {
  count = var.builtin_guardrails.enabled && length(var.builtin_guardrails.allowed_vm_skus) > 0 ? 1 : 0

  display_name = "Allowed virtual machine size SKUs"
}

resource "azurerm_management_group_policy_assignment" "allowed_vm_skus" {
  count = var.builtin_guardrails.enabled && length(var.builtin_guardrails.allowed_vm_skus) > 0 ? 1 : 0

  name                 = "allowed-vm-skus"
  display_name         = "Allowed virtual machine size SKUs"
  management_group_id  = var.management_group_id
  policy_definition_id = data.azurerm_policy_definition.allowed_vm_skus[0].id
  enforce              = var.enforce

  parameters = jsonencode({
    listOfAllowedSKUs = {
      value = var.builtin_guardrails.allowed_vm_skus
    }
  })
}

# --- Microsoft Defender for Cloud (CSPM) ------------------------------------
#
# Subscription-scoped (not management-group-scoped), since
# azurerm_security_center_subscription_pricing applies to the
# subscription the provider is authenticated against.
resource "azurerm_security_center_subscription_pricing" "this" {
  for_each = var.defender_for_cloud.enabled ? var.defender_for_cloud.plans : {}

  tier          = each.value
  resource_type = each.key
}
