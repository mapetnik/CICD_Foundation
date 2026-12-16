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

Validate a configuration change locally before a pull request:

```bash
python scripts/deployment_contract.py registry
bash scripts/validate-domain-config.sh
python scripts/environment_config.py --scope test --domain services
```

The last command resolves the selected domain without exposing protected CI
values. Supply authorized values only in a secure local environment when a
full identifier check is required.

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
