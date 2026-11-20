terraform {
  # PARTIAL backend configuration: a `backend` block can only contain
  # literal values (no variables/locals/yamldecode()), so the
  # environment-specific resource_group_name/storage_account_name/
  # container_name are supplied at `terraform init` time instead, via a
  # generated file derived from environments/<environment>.yaml:
  #
  #   ./scripts/generate-backend-config.sh <environment>
  #   terraform init -backend-config=../../environments/<environment>.backend.hcl
  #
  # See docs/architecture-guide.md.
  backend "azurerm" {
    use_oidc = true
    key      = "03-platform-connectivity.tfstate"
  }
}
