# stacks/02-platform-core
#
# Merges the former 02-platform-core (always-on central Log Analytics
# workspace + shared Key Vault) and 02-platform-core (management-group-
# scoped Azure Policy guardrails) into a single "platform core" stack, per
# the v3 Master-Blueprint's tenant/platform separation: this stack is
# scoped by environments/test.yaml and environments/prod.yaml (one apply
# per subscription), not environments/tenant.yaml.
#
# The foundation half has NO toggle — it is always applied, since its Log
# Analytics workspace and Key Vault are shared prerequisites other
# platform/workload stacks may depend on (e.g.
# stacks/04-lz-modern-workplace-infra's AVD diagnostic setting, via
# terraform_remote_state). The governance half keeps its own
# `stacks.governance.enabled` Hauptschalter so policy guardrails can still
# be rolled out independently of the always-on logging/secrets layer.
locals {
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))

  governance_enabled = try(local.config.stacks.governance.enabled, true)

  tags = merge(var.tags, {
    cost_center = local.config.naming.cost_center
    owner       = local.config.naming.owner
  })
}

# --- Foundation: Log Analytics + Key Vault (always-on) ----------------------

resource "azurerm_resource_group" "platform_core" {
  name     = "rg-platform-core-${var.environment}-${local.config.core.location_short}-${var.instance}"
  location = local.config.core.location

  tags = local.tags
}

module "logging_kv" {
  source = "../../modules/core-logging-kv"

  resource_group_name = azurerm_resource_group.platform_core.name
  location            = azurerm_resource_group.platform_core.location
  tenant_id           = local.config.core.tenant_id

  log_analytics_workspace_name = "log-platform-core-${var.environment}-${local.config.core.location_short}-${var.instance}"
  log_analytics_retention_days = var.log_analytics_retention_days
  key_vault_name                = "kv-platcore-${var.environment}-${local.config.core.location_short}-${var.instance}"

  tags = local.tags
}

# --- Governance: Azure Policy guardrails (togglable) ------------------------

data "azurerm_management_group" "landing_zone" {
  count = local.governance_enabled ? 1 : 0

  name = var.management_group_name
}

module "guardrails" {
  count  = local.governance_enabled ? 1 : 0
  source = "../../modules/gov-policy-guardrails"

  management_group_id = data.azurerm_management_group.landing_zone[0].id
  enforce              = var.enforce

  policy_definitions = {
    "deny-public-endpoints" = {
      display_name     = "Deny Public Endpoints for AI and Storage"
      description      = "Denies public IP addresses, and requires publicNetworkAccess=Disabled on Storage, Cognitive Services (Azure OpenAI) and AI Search resources."
      category         = "Network Security"
      mode             = "All"
      policy_rule_file = "${path.module}/policies/deny-public-endpoints.json"
    }
  }
}
