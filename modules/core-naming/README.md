# core-naming

Generates company-standard resource names from a small set of inputs, so
every module/stack derives names the same way instead of re-implementing
string concatenation locally.

## Usage

```hcl
module "naming" {
  source = "../../modules/core-naming"

  company_code   = "ena4"
  country_code   = "we"
  environment    = "prod"
  location_short = "weu"
  workload       = "hub"
  instance       = "001"
}

resource "azurerm_resource_group" "hub" {
  name     = module.naming.names.resource_group # "DE-ENA4-RG-HUB-PROD-WEU-001"
  location = "westeurope"
}

resource "azurerm_storage_account" "fslogix" {
  name = module.naming.storage_account_safe_name # lowercase, no hyphens, <= 24 chars
  # ...
}
```

## Inputs

See [variables.tf](./variables.tf): `company_code`, `country_code`,
`environment`, `location_short`, `workload`, `instance`.

## Outputs

| Name                      | Description                                                        |
| ------------------------- | -------------------------------------------------------------------- |
| `names`                   | Map of resource-type key -> generated hyphenated name                |
| `storage_account_safe_name` | Name safe for `azurerm_storage_account.name` (lowercase, no hyphens) |
| `prefix`                  | Company/country prefix, e.g. `"DE-ENA4"`                              |
| `suffix`                  | Workload/environment/location/instance suffix, e.g. `"HUB-PROD-WEU-001"` |

Extend `resource_type_abbreviations` in `main.tf` when a new resource type
needs a standard name.
