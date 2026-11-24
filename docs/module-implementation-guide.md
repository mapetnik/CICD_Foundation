# Module implementation guide

## Shared domain stacks

Network, AVD, and Windows 365 each have one Terraform root. Reusable child modules live under modules/ and accept normalized inputs from their domain root. Keep references, region mappings, operational defaults, and instance declarations in the environment YAML.

Maintain shared tenant metadata in `environments/tenant/00-tenant-global.yaml`.
Each workload root reads its environment's `00-global.yaml` for subscription,
tenant, naming prefix, primary location, tags, contacts and backend names.
The other YAML files describe domain resources and references. Regional map
keys select intentional per-resource placement. Platform Ops and Gallery
version publication inherit the primary location unless the Gallery version
declares an explicit placement. Tenant state continues to use the production
backend. Backend configuration and bootstrap both consume that same base file.

Run Terraform formatting, validation, and mocked tests when changing domain code. Operations follow the [deployment runbook](deployment-guide.md).
