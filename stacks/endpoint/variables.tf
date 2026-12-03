variable "environment" {
  description = "Environment name used to select scopes/<environment>.yaml."
  type        = string
}
variable "config_path" {
  type    = string
  default = null
}

