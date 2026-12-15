variable "name_prefix" {
  description = "Environment-derived prefix used for the Recovery Services vault and backup policy."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group for the AVD FSLogix storage account and backup vault."
  type        = string
}

variable "location" {
  description = "Azure region for the storage account and Recovery Services vault."
  type        = string
}

variable "storage_enabled" {
  description = "Whether to create the AVD FSLogix storage account and profile share."
  type        = bool
}

variable "storage_account_name" {
  description = "Environment-derived Azure Storage account name; it must be globally unique."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{3,24}$", var.storage_account_name))
    error_message = "storage_account_name must be 3-24 lowercase alphanumeric characters."
  }
}

variable "account_tier" {
  description = "Storage account tier selected in the environment YAML."
  type        = string

  validation {
    condition     = contains(["Premium", "Standard"], var.account_tier)
    error_message = "account_tier must be Premium or Standard."
  }
}

variable "account_kind" {
  description = "Storage account kind selected in the environment YAML."
  type        = string

  validation {
    condition     = contains(["FileStorage", "StorageV2"], var.account_kind)
    error_message = "account_kind must be FileStorage or StorageV2."
  }
}

variable "account_replication_type" {
  description = "Azure Files storage replication type selected in the environment YAML."
  type        = string

  validation {
    condition     = contains(["LRS", "ZRS", "GRS", "RAGRS", "GZRS", "RAGZRS"], var.account_replication_type)
    error_message = "account_replication_type must be a supported Azure Storage replication type."
  }
}

variable "share_name" {
  description = "Name of the SMB share used for FSLogix profiles."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", var.share_name))
    error_message = "share_name must be 3-63 lowercase letters, numbers, or hyphens, and start and end with a letter or number."
  }
}

variable "share_quota_gb" {
  description = "Maximum size of the FSLogix profile share, in GB."
  type        = number
}

variable "network_access_restricted" {
  description = "Whether to restrict the storage account firewall to the configured AVD subnet."
  type        = bool
}

variable "public_network_access_enabled" {
  description = "Whether the storage account public endpoint is enabled. Use a private endpoint when disabling it."
  type        = bool
}

variable "network_rules_bypass" {
  description = "Azure Storage firewall bypass values configured in the environment YAML."
  type        = list(string)
}

variable "allowed_subnet_ids" {
  description = "Subnet resource IDs allowed by the storage account firewall."
  type        = list(string)
}

variable "identity" {
  description = "Azure Files identity-based SMB authentication settings."
  type = object({
    type                           = optional(string)
    default_share_level_permission = optional(string)
    active_directory = optional(object({
      domain_name         = string
      domain_guid         = string
      domain_sid          = string
      storage_sid         = string
      forest_name         = string
      netbios_domain_name = string
    }))
  })

  validation {
    condition = !var.storage_enabled || (
      contains(["AADKERBEROS", "ActiveDirectory", "AADDS"], try(var.identity.type, "")) &&
      contains(
        ["None", "StorageFileDataSmbShareReader", "StorageFileDataSmbShareContributor", "StorageFileDataSmbShareElevatedContributor"],
        try(var.identity.default_share_level_permission, "")
      ) &&
      (
        var.identity.type != "ActiveDirectory" ||
        (
          var.identity.active_directory != null &&
          alltrue([
            for value in [
              try(var.identity.active_directory.domain_name, ""),
              try(var.identity.active_directory.domain_guid, ""),
              try(var.identity.active_directory.domain_sid, ""),
              try(var.identity.active_directory.storage_sid, ""),
              try(var.identity.active_directory.forest_name, ""),
              try(var.identity.active_directory.netbios_domain_name, "")
            ] : length(trimspace(value)) > 0
          ])
        )
      )
    )
    error_message = "Enabled FSLogix storage requires a supported identity type and default share permission; ActiveDirectory also requires complete domain properties."
  }
}

variable "share_access_groups" {
  description = "YAML-configured Entra groups and Azure Files SMB roles for the profile share."
  type = list(object({
    key                  = string
    object_id            = optional(string)
    group_name           = optional(string)
    role_definition_name = string
  }))
  default = []

  validation {
    condition = alltrue([
      for group in var.share_access_groups :
      can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", group.object_id)) &&
      length(trimspace(group.key)) > 0 &&
      length(trimspace(group.role_definition_name)) > 0
    ])
    error_message = "Each share access group requires a UUID object_id, a non-empty key, and a role_definition_name."
  }
}

variable "backup" {
  description = "Optional YAML-configured Azure Files backup settings."
  type = object({
    enabled = bool
    model   = optional(string)
    vault = optional(object({
      storage_mode_type             = string
      public_network_access_enabled = bool
      cross_region_restore_enabled  = bool
    }))
    policy = optional(object({
      frequency                  = string
      time                       = optional(string)
      timezone                   = string
      snapshot_retention_in_days = number
      hourly = optional(object({
        interval        = number
        start_time      = string
        window_duration = number
      }))
      retention_daily = object({
        count = number
      })
      retention_weekly = optional(object({
        count    = number
        weekdays = list(string)
      }))
      retention_monthly = optional(object({
        count             = number
        weekdays          = optional(list(string))
        weeks             = optional(list(string))
        days              = optional(list(number))
        include_last_days = optional(bool)
      }))
      retention_yearly = optional(object({
        count             = number
        months            = list(string)
        weekdays          = optional(list(string))
        weeks             = optional(list(string))
        days              = optional(list(number))
        include_last_days = optional(bool)
      }))
    }))
  })

  validation {
    condition = !var.backup.enabled || (
      var.storage_enabled &&
      contains(
        ["snapshot", "vault-standard"],
        var.backup.model == null ? "" : var.backup.model
      ) &&
      var.backup.vault != null &&
      var.backup.policy != null &&
      contains(["Daily", "Hourly"], try(var.backup.policy.frequency, "")) &&
      try(var.backup.policy.snapshot_retention_in_days, -1) >= 0 &&
      try(var.backup.policy.snapshot_retention_in_days, -1) <= 200 &&
      try(var.backup.policy.retention_daily.count, 0) >= 1 &&
      try(var.backup.policy.retention_daily.count, 0) <= 200 &&
      contains(
        ["LocallyRedundant", "GeoRedundant", "ZoneRedundant"],
        try(var.backup.vault.storage_mode_type, "")
      ) &&
      (
        try(var.backup.policy.frequency, "") != "Daily" ||
        (
          try(var.backup.policy.time, null) != null &&
          can(regex("^([01][0-9]|2[0-3]):(00|30)$", try(var.backup.policy.time, "")))
        )
      ) &&
      (
        try(var.backup.policy.frequency, "") != "Hourly" ||
        (
          try(var.backup.policy.hourly != null, false) &&
          contains([1, 2, 4, 6, 8, 12], try(var.backup.policy.hourly.interval, 0)) &&
          can(regex("^([01][0-9]|2[0-3]):(00|30)$", try(var.backup.policy.hourly.start_time, ""))) &&
          try(var.backup.policy.hourly.window_duration, 0) >= 4 &&
          try(var.backup.policy.hourly.window_duration, 0) <= 24
        )
      ) &&
      (
        var.backup.model != "vault-standard" ||
        try(var.backup.policy.snapshot_retention_in_days, -1) < try(var.backup.policy.retention_daily.count, 0)
      )
    )
    error_message = "Enabled backup requires enabled storage, a supported model and vault redundancy, and valid daily/hourly policy and retention settings."
  }
}

variable "tags" {
  description = "Environment and workload tags applied to resources."
  type        = map(string)
}
