# CICD Foundation

See the [placeholder inventory](docs/placeholder-inventory.md) and
[Deployment Controller rollout guide](docs/ci-cd-rollout-guide.md).

The foundation preserves eight independent roots and 13 registry State
bindings. Platform operations, shared images, VMs, and private AI are
selected through configuration-driven matrix waves rather than a numbered
workflow chain. [Bootstrap, root, YAML, and State mapping](docs/deployment-guide.md#foundation-deployment-order)

A Terraform platform for Azure hub-and-spoke networking, Azure Virtual Desktop, Windows 365, and tenant-wide Entra ID and Intune configuration. Use the [go-live checklist](docs/go-live-checklist.md) for rollout and repository change controls.

Maintain one ignored values file per scope for tenant, subscription, and workload identifiers. Use the tracked templates and protected CI injection. [Central scope values](values/README.md)

Operational changes go through the recursive YAML trees under `scopes/tenant/`, `scopes/test/`, and `scopes/prod/`. Start with the [deployment and operations runbook](docs/deployment-guide.md) for bootstrap, rollout, targeting, and decommissioning.

| Configuration | Roots | Deployment |
| --- | --- | --- |
| `scopes/global.yaml`, `scopes/tenant/**/*.yaml` | `stacks/identity`, `stacks/security`, `stacks/endpoint` | Tenant matrix waves |
| `scopes/test/**/*.yaml`, `scopes/prod/**/*.yaml` | `stacks/network`, `stacks/platform`, `stacks/services`, `stacks/avd`, `stacks/w365` | Infrastructure matrix waves with registry dependencies |

The repository includes [architecture](docs/architecture-guide.md), [CI/CD](docs/ci-cd-guide.md), [permissions](docs/security-and-permissions.md), and [module development](docs/module-implementation-guide.md) references. [Bootstrap scripts](bootstrap/) provision the state backends and federated identities.

Shared test and production settings live in each scope's `env.yaml`. Tenant-wide settings live in `scopes/global.yaml`. GitHub VMSS runners default to disabled in test and production. The [runner canary runbook](docs/runner-canary.md) covers the separately approved live tests.

Bootstrap entry points are numbered from 00 to 04. Start with
[00-bootstrap-all.sh](bootstrap/00-bootstrap-all.sh) for the backend, OIDC and
repository sequence. Run [04-setup-runner-rbac.sh](bootstrap/04-setup-runner-rbac.sh)
when the runner role setup is authorized. Network egress is configured per
hub or spoke in `02-network/`. See the [deployment guide](docs/deployment-guide.md).
