environment = "prod"
instance    = "001"

# --- Windows 365 ------------------------------------------------------------

w365_spoke_address_space = ["10.1.0.0/24"]

w365_spoke_subnets = {
  "snet-w365" = {
    address_prefixes = ["10.1.0.0/25"]
  }
}

fslogix_storage_account_name = "stw365fslogixweu001"

# Replace with the real Entra ID object ID of your Cloud PC users group,
# or leave as null to skip the RBAC role assignment until the group exists.
cloud_pc_user_group_object_id = null

enable_network_connection = true
domain_join_type           = "azureADJoin"

# --- Azure Virtual Desktop ---------------------------------------------------

avd_friendly_name = "Corporate Desktop"
avd_description   = "Company-standard Azure Virtual Desktop pooled host pool."

avd_host_pool_type        = "Pooled"
avd_load_balancer_type    = "BreadthFirst"
avd_max_sessions_per_host = 10
avd_start_vm_on_connect   = true
avd_validate_environment  = false

# Rotate this value periodically (e.g. every 90 days) rather than computing
# it inline, to avoid recreating the registration token on every apply.
avd_registration_token_expiration = "2027-02-17T00:00:00Z"

avd_spoke_address_space = ["10.2.0.0/24"]

avd_spoke_subnets = {
  "snet-avd" = {
    address_prefixes = ["10.2.0.0/25"]
  }
}

avd_session_host_count   = 2
avd_session_host_vm_size = "Standard_D4s_v5"
avd_local_admin_username = "avdadmin"

tags = {
  stack       = "04-lz-modern-workplace-infra"
  environment = "prod"
  managed_by  = "terraform"
}
