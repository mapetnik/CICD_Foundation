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
    company_code   = "company"
    country_code   = "de"
    environment    = "test"
    location_short = "weu"
    workload       = "app"
    instance       = "001"
  }

  assert {
    condition     = output.names["resource_group"] == "DE-COMPANY-RG-APP-TEST-WEU-001"
    error_message = "Resource group name did not match the expected CAF-style pattern."
  }

  assert {
    condition     = output.names["virtual_network"] == "DE-COMPANY-VNET-APP-TEST-WEU-001"
    error_message = "Virtual network name did not match the expected CAF-style pattern."
  }

  assert {
    condition     = output.prefix == "DE-COMPANY"
    error_message = "Prefix output did not match the expected company/country prefix."
  }

  assert {
    condition     = output.suffix == "APP-TEST-WEU-001"
    error_message = "Suffix output did not match the expected workload/environment/location/instance suffix."
  }

  assert {
    condition     = output.stack_names.resource_group == "rg-app-test-weu-001" && output.stack_names.log_analytics_workspace == "log-app-test-weu-001" && output.stack_names.key_vault == "kv-app-test-weu-001"
    error_message = "Stack-compatible names must preserve the existing pattern."
  }

  assert {
    condition     = output.names.key_vault == "DE-COMPANY-KV-A-${substr(sha256("DE-COMPANY-KV-APP-TEST-WEU-001"), 0, 8)}" && length(output.names.key_vault) == 24
    error_message = "The CAF Key Vault name must also fit within 24 characters."
  }
}

run "preserves_key_vault_name_at_length_limit" {
  command = plan

  variables {
    company_code   = "company"
    country_code   = "de"
    environment    = "test"
    location_short = "weu"
    workload       = "app12345"
    instance       = "001"
  }

  assert {
    condition     = output.stack_names.key_vault == "kv-app12345-test-weu-001" && length(output.stack_names.key_vault) == 24
    error_message = "A Key Vault name of exactly 24 characters must remain unchanged."
  }
}

run "shortens_key_vault_name_over_length_limit" {
  command = plan

  variables {
    company_code   = "company"
    country_code   = "de"
    environment    = "test"
    location_short = "weu"
    workload       = "app123456"
    instance       = "001"
  }

  assert {
    condition     = length(output.stack_names.key_vault) <= 24 && output.stack_names.key_vault == "kv-app123456-te-${substr(sha256("kv-app123456-test-weu-001"), 0, 8)}"
    error_message = "An overlong Key Vault name must use a deterministic hash and fit within 24 characters."
  }
}

run "storage_account_safe_name_has_no_hyphens_and_fits_length_limit" {
  command = plan

  variables {
    company_code   = "company"
    country_code   = "de"
    environment    = "test"
    location_short = "weu"
    workload       = "applicationwithaverylongworkloadname"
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

run "default_instance_applies_when_omitted" {
  command = plan

  variables {
    company_code   = "company"
    country_code   = "de"
    environment    = "test"
    location_short = "weu"
    workload       = "app"
  }

  assert {
    condition     = output.suffix == "APP-TEST-WEU-001"
    error_message = "instance should default to '001' when not supplied."
  }
}
