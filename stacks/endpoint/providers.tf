terraform {
  required_version = ">= 1.6.0"

  required_providers {
    msgraph = {
      source  = "microsoft/msgraph"
      version = "~> 0.6.0"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
  }
}

provider "msgraph" {
  use_oidc = true
}

provider "azuread" {
  use_oidc = true
}

