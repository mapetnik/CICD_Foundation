# Shared/common variable definitions, copied into each stack's own
# variables.tf (Terraform root modules cannot source declarations from
# outside their own directory, so this file is a canonical reference to
# copy from — not something `stacks/*` can reference directly). Keep
# per-stack copies in sync when this shared shape changes; see
# docs/module-implementation-guide.md.
#
# Stacks select the YAML file with environment and read its core location,
# location_short and environment values rather than declaring them again.

variable "environment" {
  description = "Deployment environment short name (e.g. prod, test)."
  type        = string
}
