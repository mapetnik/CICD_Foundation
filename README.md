# CICD Foundation

Author: Sebastian Staszek

Configuration-driven Terraform foundation for Azure networking, platform
operations, services, AVD, Windows 365, and tenant configuration.

The validated `v1.0.4-predeployment` design is documented in these guides:

- [Architecture](docs/architecture-guide.md): registry, YAML resolution,
  instances, State boundaries, references, and outputs.
- [Deployment](docs/deployment-guide.md): prerequisites and safe
  configuration-only changes.
- [CI/CD](docs/ci-cd-guide.md): selection, dependency waves, approvals, and
  private runner selection.
- [Security](docs/security-and-permissions.md): enforced invariants and
  remaining operator prerequisites.

Configuration is under `scopes/`. Operator-owned identifiers are supplied by
ignored `values/<scope>.yaml` files or protected CI injection; see
[values/README.md](values/README.md). Bootstrap tooling is in `bootstrap/`.

The registry defines eight roots and 13 existing State bindings. Do not change
registry bindings or State keys as part of normal configuration work.
