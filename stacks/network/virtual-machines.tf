locals {
  virtual_machines = {
    for name, vm in try(local.config.network.virtual_machines, {}) : name => vm
    if try(vm.enabled, false)
  }
}

resource "terraform_data" "virtual_machine_targets" {
  count = length(local.virtual_machines) > 0 ? 1 : 0
  lifecycle {
    precondition {
      condition = alltrue([for vm in values(local.virtual_machines) :
      try(contains(keys(local.hubs[vm.hub_ref].settings.subnets), vm.subnet_key), false)])
      error_message = "Enabled network VMs require a known subnet on an enabled managed hub."
    }
    precondition {
      condition = length(distinct([
        for vm in values(local.virtual_machines) : "${vm.hub_ref}/${vm.subnet_key}/${vm.private_ip_address}"
        if vm.private_ip_allocation == "Static"
        ])) == length([
        for vm in values(local.virtual_machines) : vm if vm.private_ip_allocation == "Static"
      ])
      error_message = "Two enabled VMs cannot use the same private IP on a subnet."
    }
  }
}

module "virtual_machines" {
  source              = "../../modules/services/virtual-machine"
  for_each            = local.virtual_machines
  name                = each.key
  api_version         = local.tenant.technical.arm_api.virtual_machines
  location            = try(local.hubs[each.value.hub_ref].region, local.config.global.location)
  resource_group_name = try(module.hubs[each.value.hub_ref].resource_group_name, "")
  subnet_id           = try(module.hubs[each.value.hub_ref].subnet_ids[each.value.subnet_key], null)
  config              = each.value
  tags                = merge(local.tags, { role = each.value.role })
  depends_on          = [terraform_data.virtual_machine_targets]
}

output "virtual_machines" {
  value = { for name, vm in module.virtual_machines : name => { id = vm.id, private_ip_address = vm.private_ip_address } }
}

