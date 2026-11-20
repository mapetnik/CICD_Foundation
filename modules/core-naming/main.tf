# Generates company-standard resource names, following the pattern
# <country>-<company>-<resource-type-abbreviation>-<workload>-<environment>-
# <location>-<instance>. Centralizing this here means every module/project
# derives names the same way instead of re-implementing string
# concatenation locally.
locals {
  prefix = upper(join("-", [
    var.country_code,
    var.company_code,
  ]))

  suffix = upper(join("-", [
    var.workload,
    var.environment,
    var.location_short,
    var.instance,
  ]))

  stack_suffix = join("-", [var.workload, var.environment, var.location_short, var.instance])

  key_vault_names = {
    for style, name in {
      caf   = "${local.prefix}-KV-${local.suffix}"
      stack = "kv-${local.stack_suffix}"
      } : style => length(name) <= 24 ? name : format(
      "%s-%s",
      trimsuffix(substr(name, 0, 15), "-"),
      substr(sha256(name), 0, 8)
    )
  }

  stack_names = {
    resource_group          = "rg-${local.stack_suffix}"
    log_analytics_workspace = "log-${local.stack_suffix}"
    key_vault               = local.key_vault_names.stack
  }

  # Microsoft Cloud Adoption Framework-style abbreviations for the resource
  # types this repository's modules create. Extend as new resource types
  # are introduced.
  resource_type_abbreviations = {
    resource_group          = "RG"
    virtual_network         = "VNET"
    subnet                  = "SNET"
    network_security_group  = "NSG"
    route_table             = "RT"
    firewall                = "FW"
    public_ip               = "PIP"
    storage_account         = "ST"
    log_analytics_workspace = "LOG"
    host_pool               = "VDPOOL"
    application_group       = "VDAG"
    workspace               = "VDWS"
    cognitive_account       = "COG"
    search_service          = "SRCH"
    private_endpoint        = "PE"
    policy_definition       = "POLICY"
    key_vault               = "KV"
  }

  names = {
    for resource_type, abbreviation in local.resource_type_abbreviations :
    resource_type => resource_type == "key_vault" ? local.key_vault_names.caf : "${local.prefix}-${abbreviation}-${local.suffix}"
  }

  # Storage account names must be 3-24 lowercase alphanumeric characters
  # with no hyphens, so they can't use the standard hyphenated pattern above.
  storage_account_safe_name = substr(
    lower(replace("st${var.company_code}${var.workload}${var.environment}${var.location_short}${var.instance}", "-", "")),
    0,
    24
  )
}
