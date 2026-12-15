mock_provider "azurerm" {}

run "first_hub_has_its_own_names" {
  command = plan
  variables {
    region              = "westeurope"
    environment         = "prod"
    company             = jsondecode(file("../../../tests/fixtures/module-identities.json")).company
    region_code         = "weu"
    resource_group_name = "rg-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-network-prod-weu-001"
    instance            = "hub-1"
    kind                = "hubs"
    tags                = {}
    config = {
      address_space = ["10.10.0.0/16"]
      subnets       = {}
    }
  }
  assert {
    condition     = output.virtual_network_name == "vnet-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-prod-weu-hubs-hub-1" && output.resource_group_name == "rg-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-network-prod-weu-001"
    error_message = "The hub must have a region- and instance-specific resource group."
  }
}

run "other_region_has_different_group" {
  command = plan
  variables {
    region              = "eastus"
    environment         = "prod"
    company             = jsondecode(file("../../../tests/fixtures/module-identities.json")).company
    region_code         = "eus"
    resource_group_name = "rg-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-network-prod-eus-001"
    instance            = "hub-1"
    kind                = "hubs"
    tags                = {}
    config = {
      address_space = ["10.41.0.0/16"]
      subnets       = {}
    }
  }
  assert {
    condition     = output.virtual_network_name == "vnet-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-prod-eus-hubs-hub-1" && output.resource_group_name == "rg-${jsondecode(file("../../../tests/fixtures/module-identities.json")).company}-network-prod-eus-001"
    error_message = "Hubs in different regions must not share a resource group."
  }
}
