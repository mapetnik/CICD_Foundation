# --- Data Collection Rules (control exactly what gets ingested) ------------
#
# One DCR per YAML entry, each sending only its configured Windows Event
# Log channels/performance counters to the central Log Analytics
# workspace - rather than the legacy "ingest everything" Log Analytics
# agent model. Consuming stacks associate these with specific VMs via
# azurerm_monitor_data_collection_rule_association, using the IDs output
# below.
resource "azurerm_monitor_data_collection_rule" "this" {
  for_each = var.data_collection_rules

  name                = "dcr-${each.key}"
  resource_group_name = var.resource_group_name
  location            = var.location
  description         = each.value.description

  destinations {
    log_analytics {
      workspace_resource_id = var.log_analytics_workspace_id
      name                  = "central-law"
    }
  }

  data_sources {
    dynamic "windows_event_log" {
      for_each = length(each.value.windows_event_log_queries) > 0 ? [1] : []

      content {
        streams        = ["Microsoft-Event"]
        x_path_queries = each.value.windows_event_log_queries
        name           = "eventLogs"
      }
    }

    dynamic "performance_counter" {
      for_each = each.value.performance_counters != null ? [1] : []

      content {
        streams                       = ["Microsoft-Perf"]
        sampling_frequency_in_seconds = each.value.performance_counters.sampling_frequency_seconds
        counter_specifiers            = each.value.performance_counters.counter_specifiers
        name                          = "perfCounters"
      }
    }
  }

  dynamic "data_flow" {
    for_each = length(each.value.windows_event_log_queries) > 0 ? [1] : []

    content {
      streams      = ["Microsoft-Event"]
      destinations = ["central-law"]
    }
  }

  dynamic "data_flow" {
    for_each = each.value.performance_counters != null ? [1] : []

    content {
      streams      = ["Microsoft-Perf"]
      destinations = ["central-law"]
    }
  }

  tags = var.tags
}

# --- Microsoft Sentinel onboarding ------------------------------------------
#
# Onboards Sentinel onto the existing central Log Analytics workspace;
# analytics rules, playbooks, etc. are deliberately out of scope here and
# left to a dedicated SecOps configuration pass once onboarding lands.
resource "azurerm_sentinel_log_analytics_workspace_onboarding" "this" {
  count = var.sentinel.enabled ? 1 : 0

  workspace_id = var.log_analytics_workspace_id
}
