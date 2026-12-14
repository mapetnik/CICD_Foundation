terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
    }
  }
}

# The azuread provider authenticates via the same federated OIDC identity
# as azurerm (same App Registration / Workload Identity Federation setup
# from bootstrap/setup-github-oidc.sh), but talks to Microsoft Graph rather
# than Azure Resource Manager. No subscription_id is relevant here.
provider "azuread" {
  use_oidc = true
}

provider "msgraph" {
  use_oidc = true
}

