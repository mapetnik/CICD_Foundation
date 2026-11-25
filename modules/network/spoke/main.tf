variable "address_space" {
  type = list(string)
}

variable "strict" {
  type = bool
}

output "address_space" {
  value = var.address_space
  precondition {
    condition = !var.strict || (length(var.address_space) > 0 && alltrue([
      for cidr in var.address_space : can(cidrnetmask(cidr)) && endswith(cidr, "/24")
    ]))
    error_message = "Role-based spoke VNets require IPv4 /24 address prefixes."
  }
}
