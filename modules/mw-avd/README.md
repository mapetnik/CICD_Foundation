# mw-avd

Encapsulates the Azure Virtual Desktop control-plane resources for one
host pool:

- A host pool (`Pooled` or `Personal`), with its registration info (the
  token session hosts use to join)
- A `Desktop` application group
- A workspace, associated with the application group
- Optionally, `session_host_count` session host VMs — Entra ID-joined (no
  on-prem AD required) via the `AADLoginForWindows` extension, and
  registered to the host pool via the standard AVD DSC extension package

Leave `session_host_count = 0` (the default) to manage session hosts via a
separate image build pipeline or VMSS/VM module instead, and join them to
the pool using the `registration_token` output.

## Usage

```hcl
module "avd" {
  for_each = {
    for name, pool in local.config.stacks.avd.host_pools : name => pool
    if local.config.stacks.avd.enabled && pool.enabled
  }
  source = "../../modules/mw-avd"

  name_prefix = trimsuffix(
    "${local.config.global.naming.workloads.avd}-${local.config.global.environment}-${local.config.global.location_short}-${each.value.name_suffix}",
    "-"
  )
  resource_group_name             = azurerm_resource_group.avd.name
  resource_group_id               = azurerm_resource_group.avd.id
  location                        = azurerm_resource_group.avd.location
  friendly_name                   = each.value.friendly_name
  description                     = each.value.description
  host_pool_type                  = each.value.host_pool_type
  load_balancer_type              = each.value.load_balancer_type
  max_sessions_per_host           = each.value.max_sessions
  registration_token_expiration   = local.config.stacks.avd.registration_token_expiration
  session_host_count              = each.value.session_host_count
  subnet_id                       = module.spoke_network.subnet_ids["snet-avd"]
  session_host_vm_size             = local.config.stacks.avd.session_host_vm_size
  local_admin_username             = local.config.stacks.avd.local_admin_username
  tags = merge(local.tags, {
    (local.config.global.naming.avd_host_pool_tag_key) = each.key
  })

  budget = each.value.budget_limit == null ? null : {
    amount         = each.value.budget_limit
    time_grain     = each.value.budget_time_grain
    tag_name       = local.config.global.naming.avd_host_pool_tag_key
    tag_value      = each.key
    contact_emails = each.value.budget_alert_recipients
    notifications  = each.value.budget_alerts
  }
}
```

The host pool map and all budget settings live in the selected environment
YAML. A null `budget_limit` creates no budget. Configured budgets filter the
shared resource group by a pool-specific tag and require YAML-configured
alert recipients and notification thresholds. Azure budgets send alerts;
they do not cap or stop spend. The budget's stable `time_static` timestamp
is rounded down to the first day of its creation month.

Each host-pool entry can also provide an `application_group_access` list.
Every item supplies a stable key, Entra group object ID, and
`role_definition_name`; the assignment is scoped to the pool's Desktop
application group. The list defaults to empty, so no group access is
granted until configured in the environment YAML.

## Inputs

See [variables.tf](./variables.tf) for the full list, including
`host_pool_type`, `load_balancer_type`, `max_sessions_per_host`,
`start_vm_on_connect`, `validate_environment`,
`registration_token_expiration`, and the session host inputs
`session_host_count`, `subnet_id`, `session_host_vm_size`,
`budget` (optional tag-filtered monthly resource-group budget) and
`local_admin_username`/`local_admin_password` (auto-generated via
`random_password` when left `null`), `source_image_reference`, and
`avd_dsc_modules_url`.

## Outputs

| Name                                | Description                                     |
| ------------------------------------- | ------------------------------------------------ |
| host_pool_id                        | Resource ID of the AVD host pool                 |
| host_pool_name                      | Name of the AVD host pool                        |
| registration_token                  | Sensitive token used by session hosts to join    |
| desktop_application_group_id        | Resource ID of the Desktop application group     |
| workspace_id                        | Resource ID of the AVD workspace                 |
| session_host_names                  | Names of provisioned session host VMs (empty if session_host_count is 0) |
| session_host_local_admin_password  | Auto-generated local admin password, if not supplied explicitly (sensitive) |
