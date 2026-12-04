# Infrastructure that runs the operations tooling for the quantum computers:
# the Fleet Ops server (API, PostgreSQL, dashboard), a backup server with its
# own data disk, and a VM copy of the lab control PC used to test updates
# before they reach the canary system.

locals {
  vms = {
    "fleet-ops-01" = {
      vm_id        = 2010
      description  = "Fleet Ops: API, PostgreSQL and dashboard"
      cores        = 4
      memory_mb    = 8192
      disk_gb      = 64
      data_disk_gb = 0
      ip           = "10.20.0.10"
      tags         = ["fleet-ops", "postgres"]
      ha           = true
    }
    "backup-01" = {
      vm_id        = 2020
      description  = "restic repository for database dumps and node configs"
      cores        = 2
      memory_mb    = 4096
      disk_gb      = 32
      data_disk_gb = 500
      ip           = "10.20.0.20"
      tags         = ["backup"]
      ha           = false
    }
    "lab-cpc-sim-01" = {
      vm_id        = 2030
      description  = "Copy of the lab control PC: updates are tried here first"
      cores        = 4
      memory_mb    = 8192
      disk_gb      = 64
      data_disk_gb = 0
      ip           = "10.20.0.30"
      tags         = ["lab", "control-pc"]
      ha           = false
    }
  }
}

resource "proxmox_virtual_environment_vm" "vm" {
  for_each = local.vms

  name        = each.key
  description = each.value.description
  node_name   = var.proxmox_node
  vm_id       = each.value.vm_id
  tags        = sort(concat(["qc-fleet", "terraform"], each.value.tags))
  on_boot     = true

  clone {
    vm_id = var.template_vm_id
    full  = true
  }

  agent {
    enabled = true
  }

  cpu {
    cores = each.value.cores
    type  = "x86-64-v2-AES"
  }

  memory {
    dedicated = each.value.memory_mb
  }

  disk {
    datastore_id = var.vm_datastore
    interface    = "scsi0"
    size         = each.value.disk_gb
    discard      = "on"
    iothread     = true
  }

  dynamic "disk" {
    for_each = each.value.data_disk_gb > 0 ? [each.value.data_disk_gb] : []
    content {
      datastore_id = var.backup_datastore
      interface    = "scsi1"
      size         = disk.value
      discard      = "on"
      iothread     = true
      backup       = false # the backup data itself is not part of the Proxmox VM backup
    }
  }

  network_device {
    bridge  = var.network_bridge
    vlan_id = var.management_vlan
  }

  initialization {
    datastore_id = var.vm_datastore

    ip_config {
      ipv4 {
        address = "${each.value.ip}/24"
        gateway = var.gateway
      }
    }

    dns {
      servers = var.dns_servers
    }

    user_account {
      username = var.admin_user
      keys     = var.ssh_public_keys
    }
  }

  operating_system {
    type = "l26"
  }

  lifecycle {
    # Keys are rotated by Ansible after the first boot.
    ignore_changes = [initialization[0].user_account]
  }
}

# If the Proxmox node fails, the cluster restarts the Fleet Ops VM on another node.
resource "proxmox_haresource" "fleet_ops" {
  for_each = { for name, vm in local.vms : name => vm if vm.ha && var.enable_ha }

  resource_id  = "vm:${proxmox_virtual_environment_vm.vm[each.key].vm_id}"
  state        = "started"
  comment      = "Managed by Terraform"
  max_restart  = 2
  max_relocate = 1
}
