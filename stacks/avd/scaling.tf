resource "azurerm_virtual_desktop_scaling_plan" "hostpool" {
  for_each = {
    for key, pool in local.hostpools : key => pool
    if try(pool.settings.scaling_plan.enabled, false) == true
  }

  name                = "scale-${local.company}-${var.environment}-${local.region_codes[each.value.region]}-${each.value.name}"
  resource_group_name = azurerm_resource_group.avd[each.value.region].name
  location            = each.value.region
  time_zone           = each.value.settings.scaling_plan.time_zone
  tags                = merge(local.tags, try(each.value.settings.tags, {}))

  dynamic "schedule" {
    for_each = each.value.settings.scaling_plan.schedules
    content {
      name                                 = schedule.value.name
      days_of_week                         = schedule.value.days_of_week
      ramp_up_start_time                   = schedule.value.ramp_up_start_time
      ramp_up_load_balancing_algorithm     = schedule.value.ramp_up_load_balancing_algorithm
      ramp_up_minimum_hosts_percent        = schedule.value.ramp_up_minimum_hosts_percent
      ramp_up_capacity_threshold_percent   = schedule.value.ramp_up_capacity_threshold_percent
      peak_start_time                      = schedule.value.peak_start_time
      peak_load_balancing_algorithm        = schedule.value.peak_load_balancing_algorithm
      ramp_down_start_time                 = schedule.value.ramp_down_start_time
      ramp_down_load_balancing_algorithm   = schedule.value.ramp_down_load_balancing_algorithm
      ramp_down_minimum_hosts_percent      = schedule.value.ramp_down_minimum_hosts_percent
      ramp_down_force_logoff_users         = schedule.value.ramp_down_force_logoff_users
      ramp_down_wait_time_minutes          = schedule.value.ramp_down_wait_time_minutes
      ramp_down_notification_message       = schedule.value.ramp_down_notification_message
      ramp_down_capacity_threshold_percent = schedule.value.ramp_down_capacity_threshold_percent
      ramp_down_stop_hosts_when            = schedule.value.ramp_down_stop_hosts_when
      off_peak_start_time                  = schedule.value.off_peak_start_time
      off_peak_load_balancing_algorithm    = schedule.value.off_peak_load_balancing_algorithm
    }
  }

  host_pool {
    hostpool_id          = module.hostpools[each.key].id
    scaling_plan_enabled = true
  }
  lifecycle {
    precondition {
      condition     = each.value.settings.type == "Pooled"
      error_message = "Scaling plans currently require a pooled host pool."
    }
  }
}
