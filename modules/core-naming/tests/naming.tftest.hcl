# modules/core-naming/tests/naming.tftest.hcl
#
# Native Terraform test suite (`terraform test`, Terraform >= 1.6), the
# template every other module's `tests/` directory should follow — see
# docs/module-implementation-guide.md. This module has no provider
# dependency and declares no resources, so every test run is a pure
# `command = plan` against the local values only (no Azure credentials or
# state required, so this also runs unmodified in CI as part of
# ci-pr.yml's "Terraform Tests" step).

run "generates_expected_names" {
  command = plan

  variables {
    company_code   = "ena4"
    country_code   = "de"
    environment    = "prod"
    location_short = "weu"
    workload       = "hub"
    instance       = "001"
  }

  assert {
    condition     = output.names["resource_group"] == "DE-ENA4-RG-HUB-PROD-WEU-001"
    error_message = "Resource group name did not match the expected CAF-style pattern."
  }

  assert {
    condition     = output.names["virtual_network"] == "DE-ENA4-VNET-HUB-PROD-WEU-001"
    error_message = "Virtual network name did not match the expected CAF-style pattern."
  }

  assert {
    condition     = output.prefix == "DE-ENA4"
    error_message = "Prefix output did not match the expected company/country prefix."
  }

  assert {
    condition     = output.suffix == "HUB-PROD-WEU-001"
    error_message = "Suffix output did not match the expected workload/environment/location/instance suffix."
  }
}

run "storage_account_safe_name_has_no_hyphens_and_fits_length_limit" {
  command = plan

  variables {
    company_code   = "ena4"
    country_code   = "de"
    environment    = "prod"
    location_short = "weu"
    workload       = "w365fslogixverylongworkloadname"
    instance       = "001"
  }

  assert {
    condition     = !strcontains(output.storage_account_safe_name, "-")
    error_message = "storage_account_safe_name must not contain hyphens (azurerm_storage_account.name requirement)."
  }

  assert {
    condition     = length(output.storage_account_safe_name) <= 24
    error_message = "storage_account_safe_name must be truncated to at most 24 characters (azurerm_storage_account.name requirement)."
  }

  assert {
    condition     = output.storage_account_safe_name == lower(output.storage_account_safe_name)
    error_message = "storage_account_safe_name must be all lowercase (azurerm_storage_account.name requirement)."
  }
}

run "defaults_apply_when_country_code_and_instance_are_omitted" {
  command = plan

  variables {
    company_code   = "ena4"
    environment    = "test"
    location_short = "weu"
    workload       = "avd"
  }

  assert {
    condition     = output.prefix == "DE-ENA4"
    error_message = "country_code should default to 'DE' when not supplied."
  }

  assert {
    condition     = output.suffix == "AVD-TEST-WEU-001"
    error_message = "instance should default to '001' when not supplied."
  }
}
