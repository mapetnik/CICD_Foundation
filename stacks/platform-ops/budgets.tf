locals {
  budget_settings = try(local.settings.subscription_budget, local.config.global.platform_management.budgets, {})
  budget_amount   = coalesce(try(local.budget_settings.amount, null), 500)
  budget_alerts   = coalesce(try(tolist(local.budget_settings.thresholds), null), tolist([80, 100]))
  budget_contacts = coalesce(try(tolist(local.config.global.contacts.budget_alert_emails), null), tolist([]))
}

resource "azurerm_consumption_budget_subscription" "monthly" {
  count = try(local.budget_settings.enabled == true, false) ? 1 : 0

  name            = "${local.company}-${var.environment}-monthly"
  subscription_id = "/subscriptions/${local.config.global.subscription_id}"
  amount          = local.budget_amount
  time_grain      = "Monthly"

  time_period {
    start_date = "${formatdate("YYYY-MM", timestamp())}-01T00:00:00Z"
  }

  dynamic "notification" {
    for_each = toset(local.budget_alerts)
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThanOrEqualTo"
      threshold_type = "Actual"
      contact_emails = local.budget_contacts
    }
  }

  lifecycle {
    # Choose the first day of the creation month once to avoid monthly replacements.
    ignore_changes = [time_period[0].start_date]

    precondition {
      condition = local.budget_amount > 0 && length(local.budget_alerts) >= 1 && length(local.budget_alerts) <= 5 && (
        length(toset(local.budget_alerts)) == length(local.budget_alerts)
      ) && alltrue([for threshold in local.budget_alerts : threshold > 0 && threshold <= 1000])
      error_message = "Specify a positive budget and one to five distinct thresholds from above zero to 1000 percent."
    }

    precondition {
      condition = length(local.budget_contacts) > 0 && alltrue([
        for email in local.budget_contacts : can(regex("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$", email))
      ])
      error_message = "Set valid alert email addresses in global.contacts.budget_alert_emails."
    }
  }
}
