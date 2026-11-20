terraform {
  required_version = ">= 1.6.0"

  required_providers {
    null = {
      source  = "hashicorp/null"
      version = "~> 3.2"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.5"
    }
  }
}

# This project has no azurerm_* resources — Intune configuration lives
# entirely in Microsoft Graph (deviceManagement/*), outside Azure Resource
# Manager scope. The CD pipeline's azure/login step (OIDC) still leaves the
# az CLI authenticated for the `az rest` calls below, the same assumption
# used by modules/mw-w365's Azure Network Connection and
# scripts/validate-w365-graph.sh.
