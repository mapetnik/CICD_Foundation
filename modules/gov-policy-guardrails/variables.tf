variable "management_group_id" {
  description = "Resource ID of the management group these policy definitions and assignments are scoped to (e.g. the output of a management-group data source/resource)."
  type        = string
}

variable "enforce" {
  description = "Whether assignments actively enforce ('Default') or only report ('DoNotEnforce'). Defaults to true (enforced) — set to false for a new policy's initial rollout/observation period."
  type        = bool
  default     = true
}

variable "policy_definitions" {
  description = <<-EOT
    Map of custom policy definitions to create and assign, keyed by a
    stable short name (used as the definition/assignment name). Each
    value:
      - display_name:                human-readable name
      - description:                 human-readable description
      - category:                    Azure Policy portal category (metadata)
      - mode:                        "All", "Indexed", etc.
      - policy_rule_file:            path to a JSON file containing the policyRule body
      - parameters_file:             optional path to a JSON file containing the parameters schema
      - assignment_parameters_file:  optional path to a JSON file containing assignment-time parameter values
  EOT
  type = map(object({
    display_name               = string
    description                = string
    category                   = string
    mode                       = optional(string, "All")
    policy_rule_file            = string
    parameters_file             = optional(string)
    assignment_parameters_file = optional(string)
  }))
}
