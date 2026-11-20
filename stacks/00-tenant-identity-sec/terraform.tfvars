environment = "prod"

break_glass_group_display_name = "sg-break-glass-emergency-access"

# Report-only until the first rollout has been reviewed against sign-in
# logs. Promote to "enabled" via a dedicated, reviewed PR.
policy_state = "enabledForReportingButNotEnforced"

included_applications = ["All"]

enable_require_mfa              = true
enable_require_compliant_device = true
