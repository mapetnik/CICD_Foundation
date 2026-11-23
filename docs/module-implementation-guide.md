# Module implementation guide

## Shared domain stacks

Network, AVD, and Windows 365 each have one Terraform root. Reusable child modules live under modules/ and accept normalized inputs from their domain root. Keep references, region mappings, operational defaults, and instance declarations in the environment YAML.

Run Terraform formatting, validation, and mocked tests when changing domain code. Operations follow the [deployment runbook](deployment-guide.md).
