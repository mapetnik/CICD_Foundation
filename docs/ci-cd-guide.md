# CI/CD orchestration

`deploy.yml` is the deployment controller. It validates configuration, derives
matrix entries from the registry and changed files, and invokes reusable PLAN
and APPLY workflows. It is intentionally not a fixed numbered chain.

## Eligibility and waves

Execution is limited to the protected `main` branch, protected ref, first run
attempt, and a non-PR event. The controller rejects other execution contexts.
On push it selects affected roots from the change set. On manual dispatch it
accepts a registered scope, tenant, or all plus domain, region, component, and
operation filters. A filter narrows the matrix; it cannot select an unknown or
disabled scope.

The registry graph produces these ordered stages:

```
tenant foundation:       identity
tenant dependent:        security, endpoint
workload foundation:     network, platform
workload dependent:      services, avd, w365
```

Dependent plans wait for the preceding apply stage. A skipped predecessor is
allowed only when no selected work requires it. Every selected root uses its
registry-provided GitHub plan/apply environment and State-writer queue.
`single` serializes production State writers; `max` permits the configured
test concurrency.

## Plan and apply controls

PLAN materializes protected values in a temporary workspace, checks the OIDC
subject before Azure login, creates an encrypted plan, attests it, and uploads
it with one-day retention. APPLY verifies the exact producer artifact before
Azure login, requires its protected environment, and consumes that artifact.
Both paths block routine use of enabled PIM configuration.

The jobs require the cutover flag, expected repository and owner IDs, expected
OIDC client IDs, and the correct environment-specific subject. Terraform
plans and applies are therefore not authorized merely by changing YAML.

## Private runner selection

The reusable PLAN and APPLY workflows run ordinary roots on `ubuntu-latest`.
For `avd` and `w365`, they resolve runner pools from all registered workload
scopes. The first lexically ordered pool that is both `enabled: true` and
`suspend_compute: false` supplies:

```
group:  cicd-foundation-<scope>
labels: self-hosted, linux, azure-private, pool-<region>-<instance>
```

If no active private pool exists, the AVD or Windows 365 job fails before
execution. Disabled or suspended pools resolve to `ubuntu-latest` and are not
eligible as private execution targets. Tenant work always resolves to
`ubuntu-latest`.

The runner lifecycle and destructive administration are separate controlled
paths. Do not treat a runner configuration toggle as authorization to create,
destroy, or bypass approval for a private pool.
