variable "resource_group_name" {
  description = "Resource group in which to create the Data Collection Rules."
  type        = string
}

variable "location" {
  description = "Azure region, e.g. westeurope."
  type        = string
}

variable "log_analytics_workspace_id" {
  description = "Resource ID of the central Log Analytics workspace Data Collection Rules send data to, and that Sentinel is onboarded onto."
  type        = string
}

variable "data_collection_rules" {
  description = <<-EOT
    YAML-configured map of Data Collection Rules, keyed by a stable short
    name (e.g. 'avd-events'), controlling exactly which Windows Event Log
    channels and performance counters are ingested from associated VMs
    (e.g. AVD session hosts) into the central Log Analytics workspace.
    Associating a DCR with specific VMs (azurerm_monitor_data_collection_rule_association)
    is left to the consuming stack, since VM resources typically live in a
    different stack than this one.
  EOT
  type = map(object({
    description               = optional(string, "")
    windows_event_log_queries = optional(list(string), [])
    performance_counters = optional(object({
      sampling_frequency_seconds = number
      counter_specifiers         = list(string)
    }), null)
  }))
  default = {}

  validation {
    condition = alltrue([
      for key, dcr in var.data_collection_rules :
      length(dcr.windows_event_log_queries) > 0 || dcr.performance_counters != null
    ])
    error_message = "Each data collection rule requires at least one windows_event_log_queries entry or a performance_counters block."
  }
}

variable "sentinel" {
  description = "YAML toggle to onboard Microsoft Sentinel onto the central Log Analytics workspace."
  type = object({
    enabled = bool
  })
  default = { enabled = false }
}

variable "tags" {
  description = "Tags applied to all resources created by this module."
  type        = map(string)
  default     = {}
}
