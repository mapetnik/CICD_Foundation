# Shared/common variable definitions, copied into each stack's own
# variables.tf (Terraform root modules cannot source declarations from
# outside their own directory, so this file is a canonical reference to
# copy from — not something `stacks/*` can reference directly). Keep
# per-stack copies in sync when this shared shape changes; see
# docs/module-implementation-guide.md.
#
# NOTE: this is the shape for stacks NOT yet migrated to the
# environments/<environment>.yaml Single Source of Truth for
# location/location_short (currently only stacks/05-lz-data-and-ai).
# Every other stack — 00-tenant-identity-sec, 01-tenant-intune-mgmt,
# 02-platform-core, 03-platform-connectivity, 04-lz-modern-workplace-infra —
# drops the `location`/`location_short` variables below in favor of
# `local.config.core.location`/`local.config.core.location_short` read
# from YAML — see docs/architecture-guide.md.

variable "environment" {
  description = "Deployment environment short name (e.g. prod, test)."
  type        = string
}

variable "location" {
  description = "Azure region (e.g. westeurope)."
  type        = string
}

variable "location_short" {
  description = "Short code for the Azure region, used in resource names (e.g. weu)."
  type        = string
}

variable "instance" {
  description = "Instance suffix distinguishing multiple deployments of the same stack in the same environment/region (e.g. 001)."
  type        = string
  default     = "001"
}

variable "tags" {
  description = "Common tags applied to all resources in a stack. Each stack overrides the default with its own 'project' tag value."
  type        = map(string)
  default = {
    managed_by = "terraform"
  }
}
