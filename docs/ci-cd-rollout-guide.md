# Granular CI/CD rollouts

A rollout selects one existing Terraform stack, then honors the enabled switches in that stack's merged YAML. An optional region and component narrow the Terraform target set. The stack and its backend key are the same for full and targeted runs.

| Scope | Stack choices |
| --- | --- |
| tenant | 00-tenant-identity-sec, 01-tenant-intune-mgmt |
| test, prod | 02-network, 03-platform-ops, 04-avd, 05-w365 |

Set both region and component to `all` for a full plan. With a single region, component `all` selects the enabled components that have regional Terraform addresses. A specific component must exist and be enabled. A bare key is accepted when it uniquely identifies a component. Use `kind.region.key` to disambiguate keys such as `pool-finance`, which appear in multiple regions. Tenant roots have no regional selector.

```bash
bash scripts/resolve-deploy-targets.sh --scope test --stack 04-avd --region westeurope --component hostpools.westeurope.pool-finance
bash scripts/resolve-deploy-targets.sh --scope test --stack 02-network --region westeurope --component spokes.westeurope.spoke-1
bash scripts/check-go-live-readiness.sh --list-placeholders --scope all --stage 02
```

The hostpool selection includes its enabled FSLogix and scaling resources. Network selections include their modeled subnet bindings and applicable peering and egress resources. Terraform can add dependencies to a targeted plan. Review those changes before apply, especially on an existing VNet, NSG, or subnet. Targeting an NSG alone selects the group and its rules. Target its VNet to reconcile subnet associations.

## GitHub Actions

Run **Granular Terraform rollout** on the protected default branch. Select `scope`, `stack`, `region`, `component`, and `action`. Select `plan` for review. An `apply` dispatch uses the configured GitHub Environment approval, then creates and applies the saved plan in the same state-scoped job. Production apply uses `prod-apply`. Protect the `tenant` and `test` environments with reviewers if those scopes also require independent approval. The existing change-based workflows continue to handle their normal push and PR events.

## GitLab CI

Run a web pipeline on the protected default branch. Set `DEPLOY_SCOPE`, `DEPLOY_STACK`, `DEPLOY_REGION`, `DEPLOY_COMPONENT`, and `DEPLOY_ACTION`. For `apply`, review the plan job and approve the manual apply job. Protect the three GitLab environments and restrict access to saved plan artifacts.

Configure a GitLab federated identity credential for each scope's Entra application. Use the GitLab issuer and exact protected-branch subject for the project. The audience is `api://AzureADTokenExchange`. Set the protected `AZURE_TENANT_CLIENT_ID`, `AZURE_TEST_CLIENT_ID`, and `AZURE_PROD_CLIENT_ID` CI variables. Grant each identity its existing state-container and stage-specific permissions. GitLab jobs request an `ARM_OIDC_TOKEN`. Keep credentials and generated plans out of source control.

Both CI systems serialize deployment jobs using the scope and stack. Azure Blob backend locks protect the state across CI systems. A saved plan can become stale if another pipeline applies first. Run a fresh plan in that case.

## Reconcile after a targeted apply

Run the same scope and stack with both selectors set to `all`. Review the full plan for drift and dependent changes that the targeted run omitted. Apply that plan through the normal approval process if the remaining changes are intended.

NSG and route table templates start disabled. Activate each NSG and route table only after reviewing its bindings. A runner subnet with the restricted NSG and drop-default route needs an approved private egress path for GitHub, package, and Azure traffic. Review Entra and AD DS connectivity before activating the identity boundary. Moving an existing subnet from a legacy NSG to a regional NSG changes which Terraform association owns the attachment. Review the full plan and schedule the transition with the network owner.

See the [placeholder inventory](placeholder-inventory.md) for activation inputs.

## Network role selectors

For `02-network`, choose `hub-1` for the regional infrastructure hub, `spoke-1` for identity and shared services, or `spoke-2` for the regional application and AVD VNet. Select `westeurope` or `northeurope` to resolve the corresponding `we/` or `ne/` folder. Spoke fragments are in `vnet-01/` and AVD fragments are in `hp-01/`. Keep the YAML instance keys stable when adding another folder. The resolver reads the merged VNet, NSG, routing, and hub edge fragments. Both CI systems plan the selected component against the existing Network state. A route, NSG, or peering dependency can appear in the same targeted plan.

For an existing Network deployment, review a full plan first to reconcile adapter address moves and any AVD subnet changes. Terraform can require that full plan before a targeted operation on the same state.
