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
      for cidr in var.address_space : can(cidrnetmask(cidr)) && endswith(cidr, "/23")
    ]))
    error_message = "Role-based hub VNets require IPv4 /23 address prefixes."
  }
}
