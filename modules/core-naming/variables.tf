variable "company_code" {
  description = "Short company code used as a naming prefix, e.g. 'ENA4'."
  type        = string
}

variable "country_code" {
  description = "Two-letter country/region code, e.g. 'DE'."
  type        = string
  default     = "DE"
}

variable "environment" {
  description = "Environment short code (dev/test/stage/prod)."
  type        = string
}

variable "location_short" {
  description = "Short code for the Azure region, used in naming (e.g. weu)."
  type        = string
}

variable "workload" {
  description = "Short workload/project name, e.g. 'hub', 'w365', 'avd'."
  type        = string
}

variable "instance" {
  description = "Instance/sequence number for this deployment, e.g. '001'."
  type        = string
  default     = "001"
}
