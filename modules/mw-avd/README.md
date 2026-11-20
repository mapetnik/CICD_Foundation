# mw-avd

Encapsulates the Azure Virtual Desktop control-plane resources for one
workload:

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
  source               = "../../modules/mw-avd"
  name_prefix          = "avd-prod-weu"
  resource_group_name  = azurerm_resource_group.this.name
  location             = azurerm_resource_group.this.location
  friendly_name        = "Corporate Desktop"
  description          = "Company-standard pooled desktop"

  host_pool_type         = "Pooled"
  load_balancer_type     = "BreadthFirst"
  max_sessions_per_host  = 10

  registration_token_expiration = timeadd(timestamp(), "48h")

  session_host_count = 2
  subnet_id          = module.spoke_network.subnet_ids["snet-avd"]

  tags = {
    environment = "prod"
    managed_by  = "terraform"
  }
}
```

> Note: `timestamp()`/`timeadd()` change on every apply, which will cause
> the registration token to be recreated each run. For production, prefer
> passing a fixed, periodically-rotated expiration via a variable/tfvars
> instead of computing it inline.

## Inputs

See [variables.tf](./variables.tf) for the full list, including
`host_pool_type`, `load_balancer_type`, `max_sessions_per_host`,
`start_vm_on_connect`, `validate_environment`,
`registration_token_expiration`, and the session host inputs
`session_host_count`, `subnet_id`, `session_host_vm_size`,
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
