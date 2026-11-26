variable "resolved_scope_json" {
  description = "Merged scope configuration supplied by the preflight wrapper."
  type        = string
  default     = null
}

variable "resolved_tenant_json" {
  description = "Merged tenant context supplied by the preflight wrapper."
  type        = string
  default     = null
}
