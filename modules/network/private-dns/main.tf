variable "profiles" {
  type = map(object({
    subscription_ref    = string
    resource_group_name = string
  }))
}

variable "zone_catalog" {
  type    = set(string)
  default = []
}

output "zone_catalog" {
  value = sort(tolist(var.zone_catalog))
}

variable "subscriptions" {
  type = map(string)
}

locals {
  suffixes = {
    blob  = "privatelink.blob.core.windows.net"
    queue = "privatelink.queue.core.windows.net"
    table = "privatelink.table.core.windows.net"
    sites = "privatelink.azurewebsites.net"
  }
}

output "zone_ids" {
  value = {
    for key, profile in var.profiles : key => {
      for service, zone in local.suffixes : service =>
      try("/subscriptions/${var.subscriptions[profile.subscription_ref]}/resourceGroups/${profile.resource_group_name}/providers/Microsoft.Network/privateDnsZones/${zone}", null)
    }
  }

  precondition {
    condition = alltrue([
      for profile in values(var.profiles) : try(
        can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", var.subscriptions[profile.subscription_ref])) &&
        trim(var.subscriptions[profile.subscription_ref], "0-") != "", false
      )
    ])
    error_message = "Each DNS profile must reference a configured, nonzero Platform Ops or Connectivity subscription ID."
  }
}
