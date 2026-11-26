# CICD Foundation

See the [placeholder inventory](docs/placeholder-inventory.md) and [granular CI/CD rollout guide](docs/ci-cd-rollout-guide.md).

The foundation deploys in root order 00-05. Platform operations, shared images, Windows VMs, and private AI share the `03-platform-ops` state. [Bootstrap, root, YAML, and state mapping](docs/deployment-guide.md#foundation-deployment-order)

A Terraform platform for Azure hub-and-spoke networking, Azure Virtual Desktop, Windows 365, and tenant-wide Entra ID and Intune configuration. Use the [go-live checklist](docs/go-live-checklist.md) for rollout and repository change controls.

Maintain one ignored values file per scope for tenant, subscription, and workload identifiers. Use the tracked examples and protected CI injection. [Central scope values](config-values/README.md)

Operational changes go through the recursive YAML trees under `environments/tenant/`, `environments/test/`, and `environments/prod/`. Start with the [deployment and operations runbook](docs/deployment-guide.md) for bootstrap, rollout, targeting, and decommissioning.

| Configuration | Roots | Deployment |
| --- | --- | --- |
| `environments/tenant/**/*.yaml` | `stacks/00-tenant-identity-sec`, `stacks/01-tenant-intune-mgmt` | Tenant workflow |
| `environments/test/**/*.yaml`, `environments/prod/**/*.yaml` | `stacks/02-network`, `stacks/03-platform-ops`, `stacks/04-avd`, `stacks/05-w365` | Domain workflow, Network before its consumers |

The repository includes [architecture](docs/architecture-guide.md), [CI/CD](docs/ci-cd-guide.md), [permissions](docs/security-and-permissions.md), and [module development](docs/module-implementation-guide.md) references. [Bootstrap scripts](bootstrap/) provision the state backends and federated identities.

Shared test and production settings live in each environment's `00-global.yaml`. Tenant-wide settings live in `environments/tenant/00-tenant-global.yaml`. GitHub VMSS runners default to disabled in test and production. The [runner canary runbook](docs/runner-canary.md) covers the separately approved live tests.

Bootstrap entry points are numbered from 00 to 04. Start with
[00-bootstrap-all.sh](bootstrap/00-bootstrap-all.sh) for the backend, OIDC and
repository sequence. Run [04-setup-runner-rbac.sh](bootstrap/04-setup-runner-rbac.sh)
when the runner role setup is authorized. Network egress is configured per
hub or spoke in `01-network/`. See the [deployment guide](docs/deployment-guide.md).
