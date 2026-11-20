variable "environment" {
  description = "Environment short code (test/prod), used to select environments/<environment>.yaml."
  type        = string
}

variable "instance" {
  description = "Instance/sequence number for this deployment."
  type        = string
  default     = "001"
}

variable "log_analytics_retention_days" {
  description = "Retention period (days) for the central Log Analytics workspace."
  type        = number
  default     = 90
}

variable "management_group_name" {
  description = "Name of the management group the policy guardrails are assigned to (e.g. the company's landing-zone management group). Not created by this project — it must already exist. Only read when stacks.governance.enabled is true."
  type        = string
  default     = ""
}

variable "enforce" {
  description = "Whether the policy assignment actively enforces ('Default'/true) or only reports ('DoNotEnforce'/false). Set to false for the initial rollout, then flip via a reviewed PR once compliance has been assessed."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Common tags applied to all resources in this stack."
  type        = map(string)
  default = {
    stack      = "02-platform-core"
    managed_by = "terraform"
  }
}
