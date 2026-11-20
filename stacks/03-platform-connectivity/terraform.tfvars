environment = "prod"
instance    = "001"

hub_address_space = ["10.0.0.0/16"]

firewall_subnet_address_prefix = "10.0.0.0/26"
firewall_sku_tier               = "Standard"

hub_subnets = {
  "snet-shared-services" = {
    address_prefixes   = ["10.0.1.0/24"]
    route_via_firewall = true
  }
  "snet-gateway" = {
    address_prefixes = ["10.0.255.0/27"]
  }
}

tags = {
  stack       = "03-platform-connectivity"
  environment = "prod"
  managed_by  = "terraform"
}
