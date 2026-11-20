terraform {
  # PARTIAL backend configuration — see
  # docs/architecture-guide.md and scripts/generate-backend-config.sh.
  backend "azurerm" {
    use_oidc = true
    key      = "04-lz-modern-workplace-infra.tfstate"
  }
}
