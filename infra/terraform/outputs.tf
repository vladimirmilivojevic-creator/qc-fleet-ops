output "vm_addresses" {
  description = "Management IP of every VM."
  value       = { for name, vm in local.vms : name => vm.ip }
}

output "ansible_inventory" {
  description = "Static inventory for the management VMs (the quantum computer nodes come from the Fleet Ops dynamic inventory)."
  value = yamlencode({
    management = {
      hosts = { for name, vm in local.vms : name => { ansible_host = vm.ip, ansible_user = var.admin_user } }
    }
  })
}
