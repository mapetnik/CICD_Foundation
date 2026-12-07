locals {
  runner_logs = { for key, runner in local.github_runners : key => <<-KQL
    FunctionAppLogs
    | extend runner = parse_json(Message)
    | where tostring(runner.pool) == "vmss-${local.runner_suffix[key]}-github"
    | extend event = tostring(runner.event)
  KQL
  }
  runner_charts = { for key, runner in local.github_runners : key => {
    "Active and queued jobs"          = "| where event == 'pool_snapshot' | project TimeGenerated, Active=toint(runner.active), Queued=toint(runner.queued)"
    "Lifecycle duration (seconds)"    = "| where event in ('provisioned', 'registered', 'job_completed', 'instance_deleted') | summarize p95=percentile(todouble(runner.duration_seconds), 95) by event, bin(TimeGenerated, 15m)"
    "Failures and orphaned instances" = "| where event endswith '_failed' or event == 'orphan_detected' | summarize Events=count() by event, bin(TimeGenerated, 15m)"
    "Estimated compute cost (EUR)"    = <<-KQL
      | where event == "vmss_inventory_sample"
      | project TimeGenerated, instances=toint(runner.observed_instances)
      | order by TimeGenerated asc
      | serialize
      | extend minutes=datetime_diff("millisecond", TimeGenerated, prev(TimeGenerated))/60000.0, previous_instances=prev(instances)
      | where minutes > 0 and minutes <= 5 and isnotnull(previous_instances)
      | extend instance_minutes=minutes*previous_instances
      | summarize InstanceMinutes=sum(instance_minutes) by bin(TimeGenerated, 1d)
      | extend EstimatedEUR=InstanceMinutes/60.0*${try(runner.monitoring.vm_sku_hourly_eur, 0)}
    KQL
  } }
  runner_alerts = {
    lifecycle-errors = "| where event endswith '_failed' or event == 'drain_timeout'"
    queue-timeout    = "| where event == 'pool_snapshot' and toint(runner.overdue_jobs) > 0"
    orphaned         = "| where event == 'orphan_detected'"
  }
  runner_alert_instances = merge([for pool, runner in local.github_runners : { for alert, query in local.runner_alerts : "${pool}/${alert}" => { pool = pool, alert = alert, query = query } }]...)
}

resource "azurerm_application_insights_workbook" "github_runners" {
  for_each            = local.github_runners
  name                = uuidv5("url", "${local.config.global.subscription_id}/${local.runner_suffix[each.key]}/github-runners")
  display_name        = each.key == "we/runner-01" ? "GitHub Runners ${var.environment}" : "GitHub Runners ${var.environment} ${each.key}"
  resource_group_name = azurerm_resource_group.github_runners[each.key].name
  location            = azurerm_resource_group.github_runners[each.key].location
  source_id           = lower(data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id)
  tags                = local.runner_tags

  data_json = jsonencode({
    version = "Notebook/1.0"
    items = concat([{
      type    = 1
      name    = "Platform Ops subscription"
      content = { json = "Target subscription: ${local.config.global.subscription_id}" }
      }], [for title, query in local.runner_charts[each.key] : {
      type = 3
      name = title
      content = {
        version      = "KqlItem/1.0"
        title        = title
        query        = "${local.runner_logs[each.key]}${query}"
        queryType    = 0
        resourceType = "microsoft.operationalinsights/workspaces"
      }
    }])
  })
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "github_runners" {
  for_each              = local.runner_alert_instances
  name                  = "${local.runner_suffix[each.value.pool]}-runner-${each.value.alert}"
  resource_group_name   = azurerm_resource_group.github_runners[each.value.pool].name
  location              = azurerm_resource_group.github_runners[each.value.pool].location
  scopes                = [data.terraform_remote_state.platform[0].outputs.log_analytics_workspace_id]
  severity              = 2
  evaluation_frequency  = "PT5M"
  window_duration       = "PT15M"
  skip_query_validation = true
  tags                  = local.runner_tags

  criteria {
    query                   = "${local.runner_logs[each.value.pool]}${each.value.query}"
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0
  }

  dynamic "action" {
    for_each = try(length(local.github_runners[each.value.pool].monitoring.action_group_ids) > 0 ? [local.github_runners[each.value.pool].monitoring.action_group_ids] : [], [])
    content {
      action_groups = action.value
    }
  }
}

moved {
  from = azurerm_application_insights_workbook.github_runners[0]
  to   = azurerm_application_insights_workbook.github_runners["we/runner-01"]
}
moved {
  from = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["lifecycle-errors"]
  to   = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["we/runner-01/lifecycle-errors"]
}
moved {
  from = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["queue-timeout"]
  to   = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["we/runner-01/queue-timeout"]
}
moved {
  from = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["orphaned"]
  to   = azurerm_monitor_scheduled_query_rules_alert_v2.github_runners["we/runner-01/orphaned"]
}

