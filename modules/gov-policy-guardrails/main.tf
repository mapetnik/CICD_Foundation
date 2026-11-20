# Custom Azure Policy definitions, scoped to a management group so they
# apply across every subscription under it, plus the corresponding
# assignment that actually enforces each one. Policy rule JSON bodies live
# in the consuming project's policies/ directory and are read via file() +
# jsondecode(), keeping the rule content reviewable as plain JSON rather
# than inlined HCL.
resource "azurerm_policy_definition" "this" {
  for_each = var.policy_definitions

  name                = each.key
  policy_type         = "Custom"
  mode                = each.value.mode
  display_name        = each.value.display_name
  description         = each.value.description
  management_group_id = var.management_group_id

  metadata = jsonencode({
    category = each.value.category
  })

  policy_rule = file(each.value.policy_rule_file)
  parameters  = each.value.parameters_file != null ? file(each.value.parameters_file) : null
}

resource "azurerm_management_group_policy_assignment" "this" {
  for_each = var.policy_definitions

  name                 = each.key
  display_name         = each.value.display_name
  description           = each.value.description
  management_group_id  = var.management_group_id
  policy_definition_id = azurerm_policy_definition.this[each.key].id
  enforce               = var.enforce

  parameters = each.value.assignment_parameters_file != null ? file(each.value.assignment_parameters_file) : null
}
