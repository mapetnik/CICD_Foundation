terraform {
  required_version = ">= 1.6.0"

  required_providers {
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
    }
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

provider "msgraph" {
  use_oidc = true
}

# This project has no azurerm_* resources - Intune configuration lives
# entirely in Microsoft Graph (deviceManagement/*), outside Azure Resource
# Manager scope. The CD pipeline's azure/login step (OIDC) still leaves the
# az CLI authenticated for the `az rest` calls below, the same assumption
# used by modules/05-w365/mw-w365's Azure Network Connection and
# scripts/validate-w365-graph.sh.
