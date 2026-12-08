# Granular CI/CD rollouts

A rollout selects one existing Terraform stack, then honors the enabled switches in that stack's merged YAML. An optional region and component narrow the Terraform target set. The stack and its backend key are the same for full and targeted runs.

| Scope | Stack choices |
| --- | --- |
| tenant | identity, endpoint |
| test, prod | network, platform, avd, w365 |

Set both region and component to `all` for a full plan. With a single region, component `all` selects the enabled components that have regional Terraform addresses. A specific component must exist and be enabled. A bare key is accepted when it uniquely identifies a component. Use `kind.region.key` to disambiguate keys such as `pool-finance`, which appear in multiple regions. Tenant roots have no regional selector.

For the first Image Builder stage, select stack `services` and component `aib-identities`, with a configured region or `all`. The saved plan may create the enabled builders' managed identities only; it rejects updates, replacements, deletions and changes to other resources. Apply it through the normal protected plan and apply workflow. Role assignments and image templates remain for a later deployment after authorization is configured.

The authorized bootstrap continuation grants the APPLY identity managed identity creation at configured AIB resource groups. The resource groups must exist before that grant can be assigned. The separate role-assignment delegation needed for the later Image Builder deployment is not yet configured.

```bash
bash scripts/resolve-deploy-targets.sh --scope test --stack avd --region westeurope --component hostpools.westeurope.pool-finance
bash scripts/resolve-deploy-targets.sh --scope test --stack network --region westeurope --component spokes.westeurope.spoke-1
bash scripts/check-go-live-readiness.sh --list-placeholders --scope all --stage 02
```

The hostpool selection includes its enabled FSLogix and scaling resources. Network selections include their modeled subnet bindings and applicable peering and egress resources. Terraform can add dependencies to a targeted plan. Review those changes before apply, especially on an existing VNet, NSG, or subnet. Targeting an NSG alone selects the group and its rules. Target its VNet to reconcile subnet associations.

## Scope values

Copy each scope example into its ignored local YAML file, or inject the
matching protected file in CI. Set `CONFIG_VALUES_TENANT_FILE`,
`CONFIG_VALUES_TEST_FILE`, and `CONFIG_VALUES_PROD_FILE` as protected
GitLab file-type variables. For GitHub Actions, set the protected multiline
`CONFIG_VALUES_TENANT`, `CONFIG_VALUES_TEST`, and `CONFIG_VALUES_PROD`
secrets in the trusted deployment context. Configure `TF_PLAN_ENCRYPTION_KEY`
where plan and apply use separate jobs. [Input and artifact handling](../values/README.md)

## GitHub Actions

Run **Granular Terraform rollout** on the protected default branch. Select `scope`, `stack`, `region`, `component`, and `action`. Select `plan` for review. An `apply` dispatch uses the configured GitHub Environment approval, then creates and applies the saved plan in the same state-scoped job. Production apply uses `prod-apply`. Protect the `tenant` and `test` scopes with reviewers if those scopes also require independent approval. Protected pushes run change-based deployment jobs. Pull requests use offline validation and mocked Terraform tests. Use **Plan Stack (protected preview)** on the protected default branch for an advisory live tenant plan.

## GitLab CI

The GitLab configuration contains validation and readiness jobs. Submit
routine deployment requests through **Granular Terraform rollout** in
GitHub Actions. Retirement of old GitLab refs, OIDC trust and state
permissions requires a separate approved cutover.
[Phase 2B writer integration](phase-2b-writer-integration.md)

## Reconcile after a targeted apply

Run the same scope and stack with both selectors set to `all`. Review the full plan for drift and dependent changes that the targeted run omitted. Apply that plan through the normal approval process if the remaining changes are intended.

NSG and route table templates start disabled. Activate each NSG and route table only after reviewing its bindings. A runner subnet with the restricted NSG and drop-default route needs an approved private egress path for GitHub, package, and Azure traffic. Review Entra and AD DS connectivity before activating the identity boundary. Moving an existing subnet from a legacy NSG to a regional NSG changes which Terraform association owns the attachment. Review the full plan and schedule the transition with the network owner.

See the [placeholder inventory](placeholder-inventory.md) for activation inputs.

## Network role selectors

For `network`, choose `hub-1` for the regional infrastructure hub, `spoke-1` for identity and shared services, or `spoke-2` for the regional application and AVD VNet. Select `westeurope` or `northeurope` to resolve the corresponding `we/` or `ne/` folder. Spoke fragments are in `vnet-01/` and AVD fragments are in `hp-01/`. Keep the YAML instance keys stable when adding another folder. The resolver reads the merged VNet, NSG, routing, and hub edge fragments. The GitHub rollout plans the selected component against the existing Network state. A route, NSG, or peering dependency can appear in the same targeted plan.

For an existing Network deployment, review a full plan first to reconcile adapter address moves and any AVD subnet changes. Terraform can require that full plan before a targeted operation on the same state.
