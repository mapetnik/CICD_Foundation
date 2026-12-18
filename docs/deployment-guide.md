# Deployment and configuration guide

This guide covers the implemented predeployment workflow. It does not replace
the required Azure and GitHub authorization work described in
[security-and-permissions.md](security-and-permissions.md).

## Prerequisites

Before the first authorized deployment, complete the repository bootstrap
sequence in `bootstrap/`: remote State backend, GitHub OIDC identities,
repository environments and variables, and optional runner RBAC. Use the
tracked templates in `values/`; do not commit `values/<scope>.yaml`.

An execution requires a registered enabled scope, valid protected values,
the configured backend, GitHub environment variables and approvals, OIDC role
assignments, and all enabled resource-specific dependencies. In particular,
private endpoints require the declared network and DNS prerequisites; AVD and
Windows 365 require the selected private runner pool when the workflow selects
one; gallery consumers require their published image output.

### Bootstrap dependency order

The existing nonproduction bootstrap is the canonical authorization path.
The backend-only helper resolves shared and environment YAML without loading
resource-domain templates. It is not a substitute for the policy, lock,
identity and workflow authorization steps in `bootstrap/00-bootstrap-all.sh`.

1. Resolve the registered scope and its backend coordinates. Create or reuse
   the dedicated storage account and missing container through Azure Resource
   Manager. Keep existing container contents and network restrictions intact.
2. Establish the reviewed repository OIDC trust, scoped roles and protected
   GitHub environment configuration. Keep State initialization separate.
3. From an authorized execution context with backend DNS, network and Blob
   data-plane access, initialize only missing State bindings and provision
   the Terraform-owned resource groups. Continue the same bootstrap to
   reconcile their scoped workload roles.
4. Deploy the network and platform producers required by enabled services.
   Image Builder roles are reconciled after the foundation and group RBAC;
   missing managed identities defer delegation without deleting existing
   delegation assignments.
5. Resume the same continuation when those identities and image destinations
   exist. Initialize the private runner through the existing protected
   runner-administration path only after its network, backend and image
   prerequisites and the privileged migration authorization are satisfied.

### TEST Greenfield authorization handoff

The protected resource-group provisioning operation reports
`authorization-required` after creating and verifying previously missing
groups. Its successful run confirms group preparation only, not workload
authorization or deployment readiness. The cutover gate must remain false.
The authorized bootstrap continuation assigns the reviewed per-group RBAC
administrator delegation and workload roles. Dispatch the same provisioning
operation again: it must report `verified` before reviewing cutover readiness.
A missing group after creation, failed authorization check or failed RBAC
reconciliation remains a workflow failure. No subscription-level mutation
rights, alternate identities or production approval exceptions are introduced.

The deployment graph uses concise phase labels and compact scope/domain
matrix keys. Deployment Preparation resolves runner targets once; reusable
PLAN and APPLY jobs consume the same route. Drift uses the same routing
contract. The existing dependency waves, protected environments, role
separation and State writer queues are unchanged. GitHub may still show
skipped phases in the graph.

### GitHub-hosted runner image updates

The signed saved-plan manifest records the exact producer image and
platform. Standard GitHub-hosted runners can receive different image builds
under the same OS label during rollout. The default comparison remains
strict for every scope. If a TEST single-domain APPLY is blocked solely by
an image build mismatch, a fresh protected manual dispatch can explicitly
set `accept_test_runner_image_update=true`. This is independent of
`accept_nonproduction_state_risk`; neither option implies the other.

The image exception accepts only a newer numeric Ubuntu build of the same
OS identifier on a GitHub-hosted linux_amd64 runner. The selected scope must
be TEST, the ref protected main, the first run attempt, and the sole
requested domain must match the signed manifest. Private runners, tenant,
production, other scopes, OS changes, downgrades and any other manifest
difference are blocked. The exact producer and consumer images are logged
when accepted. Artifact digest, attestation, configuration, provider
lockfile, Terraform version and all other manifest and State checks remain
mandatory. Never edit a saved manifest or retry APPLY alone.

After an image mismatch, dispatch a new run (fresh PLAN followed by APPLY).
Do not use the GitHub rerun button. If the consumer receives an older build,
wait for the hosted image rollout to finish or use a separately authorized,
controlled runner strategy. Production image parity remains a prerequisite;
this change does not implement a production custom image.


Container creation through ARM does not demonstrate Blob data-plane access.
An already private backend still requires an authorized private execution
context for State operations. No alternate runner, private endpoint ownership
or temporary public-network fallback is introduced here. The runner State
write interlock remains in force. Full workload configuration validation
still applies to the authorization continuation and the deployment workflows.

Validate a configuration change locally before a pull request:

```bash
python scripts/deployment_contract.py registry
bash scripts/validate-domain-config.sh
python scripts/environment_config.py --scope test --domain services
```

The last command resolves the selected domain without exposing protected CI
values. Supply authorized values only in a secure local environment when a
full identifier check is required.

## Deployment profiles and runner defaults

Configure manual deployment selection in `scopes/registry.yml`. The
workflow input `profile=auto` inherits `default_deployment_profile` unless
the selected scope specifies `deployment_profile` (or
`tenant_deployment_profile` for the tenant). Existing scopes inherit
`configured`, which retains the previous selection behavior.

| Profile | Domain selection |
| --- | --- |
| configured | All registered domains for the selected scope |
| free | Network, Platform, Services |
| standard | Free plus AVD and W365 |
| enterprise | Standard plus tenant Identity, Security and Endpoint |

The registry lists the allowed domains. The existing per-resource YAML
`enabled` switches and explicit PLAN selection rules still determine what
Terraform evaluates. Select a different preset explicitly for an individual
manual dispatch. Inspect the selection without contacting Azure or GitHub:

```bash
python scripts/deployment_contract.py deployment-selection test auto
python scripts/deployment_contract.py deployment-selection all standard
```

Profiles do not represent verified GitHub subscription entitlements, Azure
licenses or a cost estimate. They do not automatically enable or disable
resources, change a runner's mandatory private routing, change identity
privileges or remove independent approval requirements. Push reconciliation,
drift detection and State/resource-group preparation are not restricted by
manual presets, so existing State roots remain visible after configuration
changes. A profile change alone is not a resource retirement operation.

Shared runner operational thresholds live in
`scopes/global.yaml` under `tenant.runner_defaults`. Override only the
necessary values in a scope's `global.runner_defaults`, or for an individual
runner in its existing `runner.yaml`. Terraform, configuration validation
and runner readiness use that precedence in the same order. Production
capacity limits and existing security gates are independent of these defaults.

### Nonproduction State risk acceptance

The default remains strict State write-exclusion approval. For a registered
nonproduction scope permitting self-review, a protected first-attempt manual
APPLY can explicitly accept the remaining external-writer risk for one domain
using `accept_nonproduction_state_risk=true`. No persistent override is set.
Review the approved target and expected changes before dispatch. Keep other
writers and recovery operations inactive. The PLAN identity checks backend
Storage account settings before provenance is created, and APPLY still verifies
the artifact and State fingerprints with native locking. This is not a proof of
external writer exclusion. Production, tenant, push and multi-domain deployment
requests retain strict approval. See [State integrity](phase-2b-state-integrity.md).

## Configuration-only resource changes

Make normal changes by editing YAML under the owning scope and domain. Keep
one leaf path owned by one fragment. Do not edit State, workflow files,
registry bindings, or Terraform source for these operations.

### Add an instance

Copy a nearby fragment for an existing supported type, choose a unique
region/instance path and key, and add required references. For example, a
second private AI instance is a new file below:

```
scopes/test/services/ai-services/<region>/<instance>/openai.yaml
```

Use the existing `platform_ops.ai.instances` mapping and a unique key such as
`<region>/<instance>`. Provide the fields required by that type, including
network, DNS, identity, image, or budget references when applicable. Run
validation and inspect the generated PLAN before APPLY.

### Modify an instance

Edit the existing object's fragment and retain its key. The key is its stable
configuration identity; changing it can look like remove-and-create. Check
the PLAN for replacement, deletion, dependent changes, and the intended
State root. Apply the producer wave first if the modification changes an
output used by another root.

### Disable an instance

Set the object's applicable `enabled` flag to `false`. This prevents it from
being selected for the resource graph. It is appropriate for a blueprint or
future rollout, not for retiring a live object. Keep references to a disabled
object out of enabled consumers.

### Remove an instance

Removal is a deployment change, not a text cleanup. First remove or redirect
all consumers, apply those consumer changes, then remove the producer from
its configuration and review the destroy plan. Respect registry dependency
order in reverse for retirement. Do not remove a remote-State producer, a
State binding, or an output contract until all consumers and any approved
State migration have been handled.

## Operational sequence

1. Change only the owning configuration fragments and protected values when
   needed.
2. Run registry and domain validation.
3. Open a pull request and review the affected-domain selection and PLAN.
4. Merge to protected `main` or use the controlled dispatch path.
5. Approve the configured GitHub environment for each APPLY wave.
6. Review the deployment summary and retain the approved plan evidence.

The controller is the source of rollout order. Bootstrap numbers are script
order only; they do not define Terraform dependencies.
