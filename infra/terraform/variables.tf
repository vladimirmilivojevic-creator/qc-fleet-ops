variable "proxmox_endpoint" {
  description = "Proxmox VE API URL, e.g. https://pve01.dc.local:8006/"
  type        = string
}

variable "proxmox_api_token" {
  description = "API token in the form user@realm!tokenid=secret. Pass it via TF_VAR_proxmox_api_token, never commit it."
  type        = string
  sensitive   = true
}

variable "proxmox_insecure" {
  description = "Skip TLS verification (only for a lab with a self-signed certificate)."
  type        = bool
  default     = false
}

variable "proxmox_node" {
  description = "Proxmox node that hosts the VMs."
  type        = string
  default     = "pve01"
}

variable "template_vm_id" {
  description = "ID of the cloud-init template VM (Ubuntu 24.04 with qemu-guest-agent) that every VM is cloned from."
  type        = number
  default     = 9000
}

variable "vm_datastore" {
  description = "Datastore for VM disks and cloud-init drives."
  type        = string
  default     = "local-lvm"
}

variable "backup_datastore" {
  description = "Datastore for the backup server's data disk (ideally a different physical pool)."
  type        = string
  default     = "backup-zfs"
}

variable "network_bridge" {
  description = "Linux bridge connected to the management network."
  type        = string
  default     = "vmbr0"
}

variable "management_vlan" {
  description = "VLAN of the management network (control PCs, switches and PDUs live on their own VLANs)."
  type        = number
  default     = 20
}

variable "gateway" {
  description = "Default gateway of the management network."
  type        = string
  default     = "10.20.0.1"
}

variable "dns_servers" {
  description = "DNS servers handed to the VMs through cloud-init."
  type        = list(string)
  default     = ["10.20.0.1"]
}

variable "admin_user" {
  description = "User created by cloud-init; Ansible connects as this user."
  type        = string
  default     = "ops"
}

variable "ssh_public_keys" {
  description = "Public SSH keys allowed to log in as the admin user."
  type        = list(string)
  default     = []
}

variable "enable_ha" {
  description = "Register the Fleet Ops VM as a Proxmox HA resource (needs a cluster with shared storage)."
  type        = bool
  default     = true
}
