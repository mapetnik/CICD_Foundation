terraform {
  # PARTIAL backend configuration - see
  # docs/architecture-guide.md and scripts/generate-backend-config.sh.
  backend "azurerm" {
    use_oidc = true
    key      = "00-tenant-identity-sec.tfstate"
  }
}

