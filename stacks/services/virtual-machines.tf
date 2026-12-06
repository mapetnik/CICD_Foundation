locals {
  virtual_machines = {
    for name, vm in merge(try(local.config.compute_vms.domain_controllers, {}), try(local.config.compute_vms.management_hosts, {})) :
    name => vm if vm.enabled
  }
  vm_network_refs = {
    for name, vm in local.virtual_machines :
    name => try(vm.spoke_ref, null) != null ? "spokes.${vm.spoke_ref}" : "hubs.${vm.hub_ref}"
  }
  vm_networks = {
    for name, ref in local.vm_network_refs :
    name => try(data.terraform_remote_state.runner_network[0].outputs.networks[ref], null)
  }
}

resource "terraform_data" "virtual_machine_targets" {
  count = length(local.virtual_machines) > 0 ? 1 : 0
  lifecycle {
    precondition {
      condition = alltrue([
        for name, vm in local.virtual_machines : try(local.vm_networks[name].subnet_ids[vm.subnet_key] != null, false)
      ])
      error_message = "Enabled VMs require a managed hub or spoke subnet from Network state."
    }
    precondition {
      condition = length(distinct([
        for name, vm in local.virtual_machines : "${local.vm_network_refs[name]}/${vm.subnet_key}/${vm.private_ip_address}"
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
  location            = split(".", local.vm_network_refs[each.key])[1]
  resource_group_name = try(split("/", local.vm_networks[each.key].virtual_network_id)[4], "")
  subnet_id           = try(local.vm_networks[each.key].subnet_ids[each.value.subnet_key], null)
  config              = each.value
  tags                = merge(local.tags, { role = each.value.role })
  depends_on          = [terraform_data.virtual_machine_targets]
}

output "virtual_machines" {
  value = { for name, vm in module.virtual_machines : name => { id = vm.id, private_ip_address = vm.private_ip_address } }
}

