environment = "prod"
instance    = "001"

log_analytics_retention_days = 90

management_group_name = "mg-landing-zone"

# Report-only for the initial rollout. Flip to true via a dedicated,
# reviewed PR once an impact assessment against existing resources has
# been completed.
enforce = false

tags = {
  stack       = "02-platform-core"
  environment = "prod"
  managed_by  = "terraform"
}
