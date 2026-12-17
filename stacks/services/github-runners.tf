locals {
  github_runners         = { for key, runner in local.settings.github_vmss_runners : key => runner if try(runner.enabled == true, false) }
  runner_operations      = { for name, runner in local.github_runners : name => merge({ max_instances = 5, job_queue_timeout_minutes = 15, registration_timeout_minutes = 15, max_image_age_days = 30, log_retention_days = 30 }, try(local.config.global.runner_defaults, {}), { for key, value in runner : key => value if contains(["max_instances", "job_queue_timeout_minutes", "registration_timeout_minutes", "max_image_age_days", "log_retention_days"], key) }) }
  github_runners_enabled = length(local.github_runners) > 0
  budget_contacts        = try(local.config.global.contacts.budget_alert_emails, [])
  runner_network_backend = try(local.config.global.state_backend, {})
  runner_subnet_parts    = { for key, runner in local.github_runners : key => split(".", try(runner.network.runner_subnet_ref, "")) }
  functions_subnet_parts = { for key, runner in local.github_runners : key => split(".", try(runner.network.functions_subnet_ref, "")) }
  endpoints_subnet_parts = { for key, runner in local.github_runners : key => split(".", try(runner.network.private_endpoint_subnet_ref, "")) }
  runner_suffix          = { for key, runner in local.github_runners : key => key == "we/runner-01" ? local.suffix : "${local.company}-${var.environment}-${replace(key, "/", "-")}" }
  runner_networks = local.github_runners_enabled ? merge(
    data.terraform_remote_state.runner_network[0].outputs.networks,
    try(data.terraform_remote_state.runner_network[0].outputs.external_runner_spokes, {})
  ) : {}
  runner_tags = merge(local.tags, {
    workload    = "github-vmss-runners"
    environment = var.environment
  })
}

data "terraform_remote_state" "runner_network" {
  count   = local.github_runners_enabled || length(local.enabled_ai_instances) > 0 || length(local.virtual_machines) > 0 || length(local.image_builders) > 0 ? 1 : 0
  backend = "azurerm"
  config = {
    resource_group_name  = local.runner_network_backend.resource_group_name
    storage_account_name = local.runner_network_backend.storage_account_name
    container_name       = local.runner_network_backend.container_name
    key                  = yamldecode(file("${path.module}/../../scopes/registry.yml")).bindings[var.environment].network
    use_oidc             = true
    use_azuread_auth     = true
  }
}

resource "azurerm_resource_group" "github_runners" {
  for_each = local.github_runners
  name     = "${local.tenant.naming_standards.prefixes.resource_group}-${local.runner_suffix[each.key]}-github-runners"
  location = try(local.runner_subnet_parts[each.key][1], local.location)
  tags     = local.runner_tags

  lifecycle {
    precondition {
      condition     = local.logging && try(local.config.compute_gallery.enabled, false)
      error_message = "The runner pool requires existing platform logging and an enabled Compute Gallery configuration."
    }
    precondition {
      condition     = alltrue([for parts in [local.runner_subnet_parts[each.key], local.functions_subnet_parts[each.key], local.endpoints_subnet_parts[each.key]] : length(parts) == 4])
      error_message = "Use subnet references of the form spokes.region.spoke.subnet for the runner, Functions, and private endpoints."
    }
    precondition {
      condition = alltrue([
        for key, maximum in {
          max_instances                = yamldecode(file("${path.module}/../../scopes/registry.yml")).scopes[var.environment].security_profile == "production" ? 15 : 5
          job_queue_timeout_minutes    = 1440
          registration_timeout_minutes = 120
          max_image_age_days           = 365
          log_retention_days           = 730
          } : try(floor(local.runner_operations[each.key][key]) == local.runner_operations[each.key][key] &&
          local.runner_operations[each.key][key] >= (key == "log_retention_days" ? 30 : 1) &&
        local.runner_operations[each.key][key] <= maximum, false)
      ])
      error_message = "Runner operational thresholds are invalid for the target environment."
    }
    precondition {
      condition     = try(lower(each.value.monitoring.workspace_id) == lower(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id), true)
      error_message = "The retention readiness workspace must match the Function diagnostic workspace."
    }
    precondition {
      condition = try(
        try(each.value.network.private_dns_zone_ref, null) != null && try(local.settings.subscription_budget.enabled, local.config.global.platform_management.budgets.enabled, false) == true &&
        length(local.budget_contacts) > 0 &&
        alltrue([for tag in ["cost_center", "owner"] : trimspace(local.config.global.tags[tag]) != "" && !strcontains(local.config.global.tags[tag], "__")]) &&
        can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", local.config.global.subscription_id)) &&
        trim(local.config.global.subscription_id, "0-") != "" &&
        each.value.monitoring.vm_sku_hourly_eur > 0, false
      )
      error_message = "Runner activation requires a valid subscription, Platform Ops budget, alert mailbox, cost tags and hourly rate."
    }
  }
}

module "github_vmss_runners" {
  for_each = local.github_runners
  source   = "../../modules/services/github-runners"

  storage_tables_api_version = local.tenant.technical.arm_api.storage_tables

  pool = {
    name           = "vmss-${local.runner_suffix[each.key]}-github"
    location       = azurerm_resource_group.github_runners[each.key].location
    resource_group = azurerm_resource_group.github_runners[each.key].name
    vm_size        = try(each.value.vm_size, "Standard_D4ds_v5")
    source_image_id = try(
      data.terraform_remote_state.platform[0].outputs.published_image_version_ids["${each.value.image_key}/${each.value.image_version}"],
      "${data.terraform_remote_state.platform[0].outputs.managed_image_definition_ids[each.value.image_key]}/versions/${each.value.image_version}",
      "${local.config.compute_gallery.images[each.value.image_key].definition_id}/versions/${each.value.image_version}"
    )
    subnet_id = local.runner_networks[join(".", slice(local.runner_subnet_parts[each.key], 0, 3))].subnet_ids[local.runner_subnet_parts[each.key][3]]
    tags      = local.runner_tags
  }

  functions = {
    subnet_id                        = local.runner_networks[join(".", slice(local.functions_subnet_parts[each.key], 0, 3))].subnet_ids[local.functions_subnet_parts[each.key][3]]
    endpoint_subnet_id               = local.runner_networks[join(".", slice(local.endpoints_subnet_parts[each.key], 0, 3))].subnet_ids[local.endpoints_subnet_parts[each.key][3]]
    storage_dns_zones                = data.terraform_remote_state.runner_network[0].outputs.private_dns_zones[each.value.network.private_dns_zone_ref]
    webhook_secret_uri               = each.value.github.webhook_secret_uri
    webhook_secondary_secret_uri     = try(each.value.github.webhook_secondary_secret_uri, null)
    secondary_signing_key_secret_uri = try(each.value.github.secondary_signing_key_secret_uri, null)
    repository_id                    = each.value.github.repository_id
    installation_id                  = each.value.github.installation_id
    workspace_id                     = try(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id, null)
    diagnostics_enabled              = true
    control_settings = merge(try(each.value.runtime_app_settings, {}), {
      RUNNER_POOL_LABEL                   = "pool-${replace(each.key, "/", "-")}"
      RUNNER_MAX_INSTANCES                = tostring(local.runner_operations[each.key].max_instances)
      RUNNER_JOB_QUEUE_TIMEOUT_MINUTES    = tostring(local.runner_operations[each.key].job_queue_timeout_minutes)
      RUNNER_REGISTRATION_TIMEOUT_MINUTES = tostring(local.runner_operations[each.key].registration_timeout_minutes)
      RUNNER_DRAIN_TIMEOUT_MINUTES        = tostring(try(each.value.drain_timeout_minutes, 60))
    })
  }
}

resource "azurerm_management_lock" "github_runners" {
  for_each   = local.github_runners
  name       = "runner-pool-drain-required"
  scope      = azurerm_resource_group.github_runners[each.key].id
  lock_level = "CanNotDelete"
  notes      = "Runner pool protection is owned by the authorized administration path."

  depends_on = [
    module.github_vmss_runners,
    azurerm_application_insights_workbook.github_runners,
    azurerm_monitor_scheduled_query_rules_alert_v2.github_runners,
  ]
}

output "github_runner_function_principal_ids" {
  value = { for key, runner in module.github_vmss_runners : key => runner.function_principal_ids }
}

output "github_runner_deployment_targets" {
  value = { for key, runner in module.github_vmss_runners : key => runner.deployment_targets }
}

output "github_runner_control_pools" {
  value = { for key, runner in module.github_vmss_runners : key => {
    url      = "https://${runner.deployment_targets.apps.control}.azurewebsites.net"
    audience = local.github_runners[key].runtime_app_settings.RUNNER_CONTROL_AUDIENCE
  } }
}

moved {
  from = module.github_vmss_runners[0]
  to   = module.github_vmss_runners["we/runner-01"]
}
moved {
  from = azurerm_resource_group.github_runners[0]
  to   = azurerm_resource_group.github_runners["we/runner-01"]
}
moved {
  from = azurerm_management_lock.github_runners[0]
  to   = azurerm_management_lock.github_runners["we/runner-01"]
}


