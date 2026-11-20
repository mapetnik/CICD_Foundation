# mw-w365

Bundles the Azure-side resources a Windows 365 Cloud PC workload needs. Note
that Cloud PC provisioning itself (provisioning policies, images, Cloud PC
licensing) is managed through Microsoft Intune/Graph and is out of scope for
Azure Resource Manager/Terraform's `azurerm` provider — this module covers:

- A Premium Azure Files storage account for FSLogix profile containers
- An SMB file share with a configurable quota
- Optional RBAC (`Storage File Data SMB Share Contributor`) granting an
  Entra ID group of Cloud PC users access to mount their profiles
- Optionally, a Windows 365 **Azure Network Connection (ANC)** joining Cloud
  PCs to a given subnet — also not an `azurerm_*` resource (it is the
  Microsoft Graph beta `cloudPcOnPremisesConnection` resource), created here
  via an `az rest` call wrapped in a `null_resource`/`local-exec`
  provisioner, since no mature Terraform provider covers it yet. The
  request body is written to disk first (via the `local` provider) rather
  than inlined in the shell command, to avoid JSON quoting issues.

## Usage

```hcl
module "w365" {
  source                        = "../../modules/mw-w365"
  name_prefix                   = "${local.config.global.naming.workloads.w365}-${local.config.global.environment}-${local.config.global.location_short}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = azurerm_resource_group.this.location
  fslogix_storage_account_name  = local.config.global.naming.fslogix_storage_account_name
  subnet_id                     = module.spoke_network.subnet_ids["snet-w365"]
  cloud_pc_user_group_object_id = var.cloud_pc_users_group_object_id

  enable_network_connection            = true
  virtual_network_id                   = module.spoke_network.virtual_network_id
  network_connection_resource_group_id = azurerm_resource_group.this.id
  domain_join_type                     = "azureADJoin"

  tags = local.tags
}
```

## Inputs

See [variables.tf](./variables.tf) for the full list, including
`network_access_restricted` (defaults to `true`, denying public access and
restricting to `subnet_id`), `cloud_pc_user_group_object_id` (skip the role
assignment by leaving it `null`), and `enable_network_connection` plus its
`virtual_network_id`/`network_connection_resource_group_id`/
`ad_domain_name`/`organizational_unit`/`domain_join_type` inputs.

## Outputs

| Name                             | Description                                        |
| --------------------------------- | ----------------------------------------------------- |
| fslogix_storage_account_id       | Resource ID of the FSLogix storage account            |
| fslogix_storage_account_name     | Name of the FSLogix storage account                    |
| fslogix_share_url                | UNC path to the FSLogix profile container share        |
| network_connection_payload_path | Path to the generated ANC Graph API payload (troubleshooting) |

## Post-deploy validation

`scripts/validate-w365-anc-status.sh` confirms the ANC's `healthCheckStatus`
is `passed`, not just that the create call succeeded — Microsoft's health
check runs asynchronously after creation and can stay `pending`/`running`
for several minutes, so `deploy-environment.yml` treats this check as non-blocking.
