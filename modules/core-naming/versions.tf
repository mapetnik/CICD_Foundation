terraform {
  required_version = ">= 1.6.0"

  # No provider blocks: this module only computes names from locals and
  # declares no resources/data sources, so it has no provider dependency
  # of its own.
}
