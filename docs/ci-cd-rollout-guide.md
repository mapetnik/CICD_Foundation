# Deployment Controller and granular rollouts

The `Coordinated Deployment` workflow is the single deployment entry point.
Dispatch it from protected `main` with `scope`, `stack`, `action`, `region`, and
`component`.

## Selection and discovery

Preflight validates the merged YAML, resolves the request against
`scopes/registry.yml`, and derives two logical stages:

- Tenant Domains: Identity, Security, Endpoint.
- Azure Infrastructure Domains: Network, Platform, Services, AVD, W365.

Registry dependencies form two waves in each applicable stage. Foundation
domains run first; dependents run only after upstream APPLY succeeds, or after
the PLAN-only foundation wave when no APPLY was requested. `need` and
`matrix.request` preserve the same reusable PLAN/APPLY identities, permissions,
state locks, and environment approvals.

```mermaid
flowchart LR
    A[Preflight / Discovery] --> B[Deployment Preparation]
    A --> T1[Tenant Wave 1<br/>Identity]
    T1 --> T2[Tenant Wave 2<br/>Security + Endpoint]
    A --> I1[Infrastructure Wave 1<br/>Network + Platform + W365]
    I1 --> I2[Infrastructure Wave 2<br/>Services + AVD]
    B --> S[Deployment / Summary]
    T2 --> S
    I2 --> S
```

## Scope and domain selection

| Scope | Domain choices |
| --- | --- |
| `tenant` | `identity`, `security`, `endpoint` |
| `test`, `prod` | `network`, `platform`, `services`, `avd`, `w365` |
| `all` | All enabled domains in the selected stage graph |

Select one domain with `stack=<domain>`, or coordinate all enabled domains with
`stack=all`. `scope=all` includes enabled Tenant and workload selections.
Push-triggered runs use the same resolver with Git changes to select affected
domains; manual dispatches select the requested registry binding.

With both region and component set to `all`, PLAN covers the selected root.
For workload roots, a region or component can restrict Terraform targets.
Tenant roots do not accept a regional selector. A specific component must
exist and be enabled. Use qualified names such as
`hostpools.westeurope.pool-finance` to avoid ambiguity.

```bash
# Preview one domain
gh workflow run deploy.yml --ref main \
  -f scope=tenant -f stack=identity -f action=plan \
  -f region=all -f component=all

# Coordinate all enabled domains
gh workflow run deploy.yml --ref main \
  -f scope=all -f stack=all -f action=plan \
  -f region=all -f component=all
```

## PLAN, approval and APPLY

`plan` runs the protected reusable PLAN workflow. It verifies repository,
commit, environment, provider lock, scope values, State fingerprints, and
dependency fingerprints before Azure login. PLAN writes an encrypted,
attested saved plan and publishes non-sensitive aggregate resource counts.

`apply` repeats the same selection in the dependency waves, verifies protected
Environment approval, downloads and validates the matching encrypted PLAN,
rechecks live State, and applies that exact plan with native locking. PLAN and
APPLY never share an execution identity. Skipped or blocked work is reported
with its actual GitHub result; no successful deployment is inferred.

`initialize-state` and `provision-resource-groups` select only the Preparation
stage and retain their dedicated protected environments and identities.

## Scope values and dynamic references

Templates under `scopes/global.yaml`, `scopes/tenant/`, `scopes/test/`, and
`scopes/prod/` are configuration data. `values/tenant.example.yaml`,
`values/test.example.yaml`, and `values/prod.example.yaml` list operator-owned
placeholders. Copy the matching example to its ignored local file or inject it
through the protected `CONFIG_VALUES_*` GitHub secret.

Global standards, scope settings, and domain fragments are merged in the
resolver. Internally managed IDs are derived through stable references and
remote State:

- Gallery image definitions derive from the managed Gallery and stable image keys.
- AVD session-host images resolve through Platform State.
- AVD and Services subnet, Private DNS, and workspace references resolve through
  Network or Platform State.
- Tenant stacks use the production backend while retaining their own State keys.

Placeholder resolution is required only when an enclosing configuration is
active. Dormant features may retain empty values.

After a targeted APPLY, run the same scope and domain with `region=all` and
`component=all` to reconcile omitted dependencies and detect drift.
