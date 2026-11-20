# core-naming

Generates company-standard resource names from a small set of inputs, so
every module/stack derives names the same way instead of re-implementing
string concatenation locally.

## Usage

```hcl
locals {
  config = yamldecode(file("${path.module}/../../environments/${var.environment}.yaml"))
}

module "naming" {
  source = "../../modules/core-naming"

  company_code   = local.config.global.company_code
  country_code   = local.config.global.country_code
  environment    = local.config.global.environment
  location_short = local.config.global.location_short
  workload       = local.config.global.naming.workloads.hub
  instance       = local.config.global.naming.instances.platform_connectivity
}

resource "azurerm_resource_group" "hub" {
  name     = module.naming.names.resource_group
  location = local.config.global.location
}

resource "azurerm_storage_account" "fslogix" {
  name = module.naming.storage_account_safe_name # lowercase, no hyphens, <= 24 chars
  # ...
}
```

## Inputs

See [variables.tf](./variables.tf): `company_code`, `country_code`,
`environment`, `location_short`, `workload`, `instance`. `country_code` is
required; callers that previously relied on its default must supply it.

## Outputs

| Name                      | Description                                                        |
| ------------------------- | -------------------------------------------------------------------- |
| `names`                   | Map of resource-type key -> generated hyphenated name                |
| `stack_names`             | Legacy stack names for resource group, Log Analytics and Key Vault    |
| `storage_account_safe_name` | Name safe for `azurerm_storage_account.name` (lowercase, no hyphens) |
| `prefix`                  | Company/country prefix                                               |
| `suffix`                  | Workload/environment/location/instance suffix                       |

Extend `resource_type_abbreviations` in `main.tf` when a new resource type
needs a standard name.

`stack_names` preserves existing stack naming without the company and country
prefix. Both `stack_names.key_vault` and `names.key_vault` shorten names
longer than 24 characters using an eight-character hash of the full name.
This changes overlong CAF names previously returned by `names.key_vault`;
review plans for resource replacement and ensure names are globally unique.
