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
# `stacks.governance.enabled` Main switch so policy guardrails can still
# be rolled out independently of the always-on logging/secrets layer.
locals {
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))

  governance_enabled = try(local.config.stacks.governance.enabled, true)

  builtin_guardrails_enabled = local.governance_enabled && try(local.config.stacks.governance.builtin_guardrails.enabled, false)
  defender_for_cloud_enabled = try(local.config.stacks.governance.defender_for_cloud.enabled, false)
  governance_extras_enabled  = local.builtin_guardrails_enabled || local.defender_for_cloud_enabled

  operations_enabled = try(local.config.stacks.operations.enabled, false)

  tags = merge(local.config.global.tags, local.config.global.stack_tags.platform_core, {
    cost_center = local.config.global.tags.cost_center
    owner       = local.config.global.tags.owner
    environment = local.config.global.environment
  })
}

# --- Foundation: Log Analytics + Key Vault (always-on) ----------------------

module "naming" {
  source = "../../modules/core-naming"

  company_code   = local.config.global.company_code
  country_code   = local.config.global.country_code
  environment    = local.config.global.environment
  location_short = local.config.global.location_short
  workload       = local.config.global.naming.workloads.platform_core
  instance       = local.config.global.naming.instances.platform_core
}

module "key_vault_naming" {
  source = "../../modules/core-naming"

  company_code   = local.config.global.company_code
  country_code   = local.config.global.country_code
  environment    = local.config.global.environment
  location_short = local.config.global.location_short
  workload       = local.config.global.naming.workloads.platform_core_key_vault
  instance       = local.config.global.naming.instances.platform_core
}

resource "azurerm_resource_group" "platform_core" {
  name     = module.naming.stack_names.resource_group
  location = local.config.global.location

  tags = local.tags
}

module "logging_kv" {
  source = "../../modules/core-logging-kv"

  resource_group_name = azurerm_resource_group.platform_core.name
  location            = azurerm_resource_group.platform_core.location
  tenant_id           = local.config.global.tenant_id

  log_analytics_workspace_name = module.naming.stack_names.log_analytics_workspace
  log_analytics_retention_days = local.config.stacks.platform_core.log_retention_days
  key_vault_name               = module.key_vault_naming.stack_names.key_vault

  tags = local.tags
}

# --- Governance: Azure Policy guardrails (togglable) ------------------------

data "azurerm_management_group" "landing_zone" {
  count = local.governance_enabled ? 1 : 0

  name = local.config.stacks.governance.management_group_name
}

module "guardrails" {
  count  = local.governance_enabled ? 1 : 0
  source = "../../modules/gov-policy-guardrails"

  management_group_id = data.azurerm_management_group.landing_zone[0].id
  enforce             = local.config.stacks.governance.enforce

  policy_definitions = {
    for name, definition in local.config.stacks.governance.policy_definitions :
    name => merge(definition, {
      policy_rule_file = "${path.module}/${definition.policy_rule_file}"
    })
  }
}

# Built-in guardrails (allowed locations / VM SKUs) and Defender for Cloud
# CSPM are kept in a separate module from the custom guardrails above,
# since they resolve Azure's own built-in policy definitions and manage a
# subscription-scoped resource (Defender pricing) rather than custom,
# management-group-scoped ones.
module "governance_extras" {
  count  = local.governance_extras_enabled ? 1 : 0
  source = "../../modules/core-governance"

  management_group_id = local.governance_enabled ? data.azurerm_management_group.landing_zone[0].id : null
  enforce             = try(local.config.stacks.governance.enforce, true)

  builtin_guardrails = try(local.config.stacks.governance.builtin_guardrails, { enabled = false })
  defender_for_cloud = try(local.config.stacks.governance.defender_for_cloud, { enabled = false })
}

# --- SecOps & Observability: Data Collection Rules + Sentinel onboarding ---

module "operations" {
  count  = local.operations_enabled ? 1 : 0
  source = "../../modules/core-operations"

  resource_group_name        = azurerm_resource_group.platform_core.name
  location                   = azurerm_resource_group.platform_core.location
  log_analytics_workspace_id = module.logging_kv.log_analytics_workspace_id

  data_collection_rules = try(local.config.stacks.operations.data_collection_rules, {})
  sentinel              = try(local.config.stacks.operations.sentinel, { enabled = false })

  tags = local.tags
}
