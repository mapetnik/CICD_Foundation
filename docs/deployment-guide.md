# Enterprise deployment and operations runbook

See the [placeholder inventory](placeholder-inventory.md) and [granular CI/CD rollout guide](ci-cd-rollout-guide.md).

Use the [go-live checklist](go-live-checklist.md) to track prerequisites, state ownership, and phase approvals.

Engineers configure the platform through pull requests to `scopes/tenant/**/*.yaml` and `scopes/<env>/**/*.yaml`. The main deployment workflow calls the tenant workflow for Conditional Access and Intune first, then runs Network before the subscription roots that consume its outputs. Each Terraform root has its own state.

| Parameter file | Edit here |
| --- | --- |
| `scopes/global.yaml` | Tenant naming and bootstrap settings |
| `scopes/tenant/identity/` | Conditional Access and emergency access |
| `scopes/tenant/endpoint/` | Intune templates and update rings |
| `scopes/<env>/00-global.yaml` | Subscription, tags, state backend, bootstrap metadata, and monthly budget |
| `scopes/<env>/network/` | Hubs, spokes, egress profiles, route tables, appliances, and gateways |
| `scopes/<env>/platform/` | GitHub runners, logging, monitoring, policy, Defender, and Sentinel |
| `scopes/<env>/services/shared-images/` | Shared Compute Gallery image catalog |
| `scopes/<env>/services/compute/` | Domain controllers and management hosts |
| `scopes/<env>/platform/ai-services/` | Private OpenAI, model deployments, and Search |
| `scopes/<env>/avd/` | Host pools, application groups, workspaces, and registration-token expiration |
| `scopes/<env>/w365/` | Cloud PC provisioning policies |

Use `test` or `prod` for `<env>`. Preflight recursively merges mappings and rejects repeated leaf paths, including repeated values. Terraform reads the fragments for its root. A change to the tenant global file selects enabled tenant stacks and subscription domains. Subscription global changes select enabled domains in that subscription.


## Foundation deployment order

Run bootstrap in order. The bootstrap scripts prepare shared prerequisites for the roots in the same table.

| Bootstrap | Terraform root | Environment YAML | State key stem |
| --- | --- | --- | --- |
| `00-bootstrap-all.sh` orchestrates steps 01-03 | All roots | `tenant/00-global.yaml`, `{test,prod}/00-global.yaml` | Per root |
| `01-setup-azure-backend.sh` | `stacks/identity` | `tenant/identity/` | `identity` |
| `02-setup-github-oidc.sh` | `stacks/endpoint` | `tenant/endpoint/` | `endpoint` |
| `03-setup-github-repo.sh` | `stacks/network` | `{test,prod}/network/` | `network` |
| `04-setup-runner-rbac.sh` for the optional runner pool | `stacks/platform` | `platform/`, `services/shared-images/`, `services/compute/`, and `services/ai-services/` | `platform-ops` |
| Shared bootstrap prerequisites | `stacks/avd` | `{test,prod}/avd/` | `avd` |
| Shared bootstrap prerequisites | `stacks/w365` | `{test,prod}/w365/` | `w365` |

Bootstrap numbers express script order. Root numbers express deployment order. Platform operations, shared images, VMs, and AI use the same `platform` state. The subscription keys retain `greenfield/<domain>.tfstate` in prod and `greenfield/test/<domain>.tfstate` in test.

### Windows VM state cutover

If the Network state already contains `module.virtual_machines` resources, move those VM instances to the corresponding module addresses in the existing Platform Ops state before planning the affected environment. Pause automation during the approved state transfer, back up both states, and review both plans for unintended VM deletion or recreation. The Network workflow stops when it finds legacy VM resources. Default blueprints start disabled and need no transfer.

### Shared image state cutover

Before the first live deployment on this revision, inspect the existing AVD state for `azurerm_shared_image_version.published` addresses sourced from the shared catalog. If any exist, pause applies for both roots and back up both states. Transfer ownership of each shared address to the matching Platform Ops address with an authorized state-only migration. Import the existing Azure resource ID into Platform Ops and remove its AVD state entry under the same change window. Verify both plans before resuming automation. Legacy publications from `avd.gallery_images` stay in AVD. The AVD resource has deletion protection so a historical state entry blocks the plan until reconciled.

Prod configures `dc-01` in zone 1 at `10.10.2.4` and `dc-02` in zone 2 at `10.10.2.5` on `we-prod-snet-identity`. Both VMs start disabled with auto-shutdown off. Before enabling either, confirm the VM SKU and managed-disk SKU are available in both zones and promote `dc-02` into the existing domain after `dc-01` is available.


## A. Bootstrap Azure and GitHub

Use Bash with Azure CLI, GitHub CLI, jq, Mike Farah yq v4, Python 3, and Terraform 1.9.5. Sign in as a bootstrap administrator who can create app registrations, consent to Microsoft Graph application permissions, assign Azure roles, and administer the GitHub repository. Populate the [central scope values](../values/README.md) before running the commands below.

On Windows with Git Bash, install jq for the current user with `winget install --id jqlang.jq --exact --scope user`. Restart Git Bash or add `$LOCALAPPDATA/Microsoft/WinGet/Links` to its `PATH`, then verify `jq --version`. The readiness check requires jq 1.6 or newer.

### Create the remote state backends

To bootstrap locally before the first push, populate the tenant ID, subscription ID and backend entries in `values/test.yaml` and `values/prod.yaml`. Then run:

```bash
bash scripts/bootstrap-azure-backend.sh test
bash scripts/bootstrap-azure-backend.sh prod
```

The helper signs in to the configured tenant, selects the YAML subscription and provisions the resource group, ZRS storage account and private blob container. It enables blob versioning and soft delete. The operator needs Resource Manager provisioning access and **Storage Blob Data Contributor** at a scope that covers the storage account once created.

Optional `--region` and `--tenant` arguments must match the central YAML. An explicit prefix must match the configured backend naming pattern. Omitting the prefix uses the central backend names directly.

The following Azure CLI commands are the equivalent manual procedure.

Use separate storage accounts in the test and production subscriptions. Production and tenant roots use the backend settings in `scopes/prod/env.yaml` with distinct state keys. The backend helper generates ignored `*.backend.hcl` files for Terraform. Align the storage account names in the YAML with globally available names. The bootstrap operator needs Storage Blob Data Contributor on each state account to create its container.

Set `global.bootstrap.state_storage_sku` independently for TEST and PROD. The default is `Standard_ZRS`; select another supported SKU only after checking availability and resilience requirements in the chosen region. This setting provisions new backend storage and does not change Terraform state keys.

```bash
set -euo pipefail
tenant_config=$(python scripts/environment_config.py --scope tenant --require-values)
tenant=$(jq -er '.global.tenant_id' <<<"$tenant_config")
az login --tenant "$tenant"
gh auth status

for env in test prod; do
  cfg=$(python scripts/environment_config.py --scope "$env" --require-values)
  sub=$(jq -er '.global.subscription_id' <<<"$cfg")
  rg=$(jq -er '.global.state_backend.resource_group_name' <<<"$cfg")
  account=$(jq -er '.global.state_backend.storage_account_name' <<<"$cfg")
  location=$(jq -er '.global.location' <<<"$cfg")
  container=$(jq -er '.global.state_backend.container_name' <<<"$cfg")
  az account set --subscription "$sub"
  az group create --name "$rg" --location "$location"
  az storage account create --resource-group "$rg" --name "$account" \
    --location "$location" --sku Standard_ZRS --kind StorageV2 \
    --https-only true --min-tls-version TLS1_2 \
    --allow-blob-public-access false --allow-shared-key-access false
  az storage account blob-service-properties update --resource-group "$rg" \
    --account-name "$account" --enable-versioning true \
    --enable-delete-retention true --delete-retention-days 30 \
    --enable-container-delete-retention true --container-delete-retention-days 30
  az storage container create --account-name "$account" --name "$container" --auth-mode login
done
```

The production base supplies the shared backend for production and tenant. The test base supplies the separate test backend. For an existing installation, use the current backend coordinates in the matching central values files. The domain roots use `greenfield/<domain>.tfstate` for production and `greenfield/test/<domain>.tfstate` for test.

### Create OIDC identities and grant access

The following creates the two subscription deployment identities and registers the Azure resource providers. The scoped custom role is defined in `bootstrap/azure-custom-role.json`. Runner first provisioning uses the separate `initialize` action in `runner-admin.yml`, with the protected Environment and temporary provisioning identity described in the [runner canary runbook](runner-canary.md).

```bash
tenant_config=$(python scripts/environment_config.py --scope tenant --require-values)
org=$(jq -er '.global.bootstrap.github.org' <<<"$tenant_config")
repo=$(jq -er '.global.bootstrap.github.repo' <<<"$tenant_config")
gh_repo="$org/$repo"
graph=00000003-0000-0000-c000-000000000000
cloudpc=$(az ad sp show --id "$graph" \
  --query "appRoles[?value=='CloudPC.ReadWrite.All' && contains(allowedMemberTypes, 'Application')].id | [0]" -o tsv)
test -n "$cloudpc"

federate_environment() {
  local app="$1" environment="$2"
  local credential
  credential=$(jq -cn --arg environment "$environment" --arg repository "$gh_repo" '{
    name: ("github-" + $environment),
    issuer: "https://token.actions.githubusercontent.com",
    subject: ("repo:" + $repository + ":environment:" + $environment),
    audiences: ["api://AzureADTokenExchange"]
  }')
  az ad app federated-credential create --id "$app" --parameters "$credential"
}

for env in test prod; do
  cfg=$(python scripts/environment_config.py --scope "$env" --require-values)
  sub=$(jq -er '.global.subscription_id' <<<"$cfg")
  az account set --subscription "$sub"
  for provider in Microsoft.Network Microsoft.Storage Microsoft.Compute Microsoft.DesktopVirtualization Microsoft.Insights Microsoft.OperationalInsights Microsoft.KeyVault; do
    az provider register --namespace "$provider" --wait
  done
  name=$(jq -er '.global.bootstrap.oidc_app_display_name' <<<"$cfg")
  app=$(az ad app create --display-name "$name" --query appId -o tsv)
  principal=$(az ad sp create --id "$app" --query id -o tsv)
  federate_environment "$app" "$env"
  federate_environment "$app" "$env-plan"
  if [[ "$env" == prod ]]; then federate_environment "$app" prod-apply; fi

  role="CICD Foundation Terraform Operator ($env)"
  role_definition=$(jq --arg role "$role" --arg scope "/subscriptions/$sub" \
    '.Name = $role | .AssignableScopes = [$scope]' bootstrap/azure-custom-role.json)
  az role definition create --role-definition "$role_definition"
  az role assignment create --assignee-object-id "$principal" \
    --assignee-principal-type ServicePrincipal --role "$role" --scope "/subscriptions/$sub"

  rg=$(jq -er '.global.state_backend.resource_group_name' <<<"$cfg")
  account=$(jq -er '.global.state_backend.storage_account_name' <<<"$cfg")
  container=$(jq -er '.global.state_backend.container_name' <<<"$cfg")
  state_id=$(az storage account show --resource-group "$rg" --name "$account" --query id -o tsv)
  az role assignment create --assignee-object-id "$principal" \
    --assignee-principal-type ServicePrincipal --role "Storage Blob Data Contributor" \
    --scope "$state_id/blobServices/default/containers/$container"

  az ad app permission add --id "$app" --api "$graph" --api-permissions "$cloudpc=Role"
  az ad app permission admin-consent --id "$app"
  gh variable set "AZURE_${env^^}_CLIENT_ID" --repo "$gh_repo" --body "$app"
done
```

Record the application IDs and reuse them when retrying a partial bootstrap. Allow for role and consent propagation. `CloudPC.ReadWrite.All` grants tenant-wide access to Windows 365. Use separate policy instance names and disjoint test and production assignment groups in a shared tenant, or separate tenants when isolation is required. [Microsoft Graph create policy permissions](https://learn.microsoft.com/en-us/graph/api/virtualendpoint-post-provisioningpolicies?view=graph-rest-1.0).

### Prepare Azure Virtual Desktop service permissions

For dedicated AVD subscriptions in the same tenant, assign the Windows Virtual Desktop service principal the role for the feature you enable. Use scopes containing your session hosts for Start VM on Connect, and the appropriate subscription scope for scaling. [AVD service principal role assignments](https://learn.microsoft.com/en-us/azure/virtual-desktop/service-principal-assign-roles).

```bash
avd_principal=$(az ad sp show --id 9cdead84-a844-4324-93f2-b2e6bb768d07 --query id -o tsv)
for env in test prod; do
  cfg=$(python scripts/environment_config.py --scope "$env" --require-values)
  sub=$(jq -er '.global.subscription_id' <<<"$cfg")
  az role assignment create --assignee-object-id "$avd_principal" \
    --assignee-principal-type ServicePrincipal \
    --role "Desktop Virtualization Power On Contributor" --scope "/subscriptions/$sub"
done
```

For optional power-management autoscale, assign `Desktop Virtualization Power On Off Contributor` before creating the first scaling plan. [AVD autoscale prerequisites](https://learn.microsoft.com/en-us/azure/virtual-desktop/autoscale-scaling-plan).

### Configure GitHub environment protection

```bash
tenant_config=$(python scripts/environment_config.py --scope tenant --require-values)
reviewer=$(jq -er '.global.bootstrap.github.prod_reviewers[0]' <<<"$tenant_config")
reviewer_id=$(gh api "users/$reviewer" --jq .id)
for env in test prod prod-apply test-plan prod-plan; do
  reviewers='[]'
  branch_policy='null'
  case "$env" in
    prod-apply|test-plan|prod-plan)
      reviewers=$(jq -cn --argjson id "$reviewer_id" '[{type: "User", id: $id}]')
      ;;
  esac
  if [[ "$env" != *-plan ]]; then
    branch_policy='{"protected_branches":false,"custom_branch_policies":true}'
  fi
  jq -cn --argjson reviewers "$reviewers" --argjson branches "$branch_policy" '{
    prevent_self_review: ($reviewers | length > 0),
    reviewers: $reviewers,
    deployment_branch_policy: $branches
  }' | gh api --method PUT "repos/$gh_repo/environments/$env" --input -
  if [[ "$env" != *-plan ]]; then
    gh api --method POST "repos/$gh_repo/environments/$env/deployment-branch-policies" -f name=main
  fi
done
```

In repository settings, ensure `prod-apply` requires reviewers and restrict both `test` and `prod` deployment environments to the trusted branches used for dispatch. The PR plan environments have access to the deployment identities in the shipped setup. Require a trusted reviewer to approve those jobs before they run and disable administrator bypass where supported. Verify your GitHub plan supports required reviewers before introducing live deployment identities. Protect `main` with pull requests, required CI checks and CODEOWNERS review. [GitHub deployment environment protection](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

For tenant roots, create the `tenant` environment and run `bash bootstrap/02-setup-github-oidc.sh --target tenant -o "$org" -r "$repo"`. Set the reported `AZURE_TENANT_CLIENT_ID` repository variable. Assign its service principal Storage Blob Data Contributor on the production state container as shown above. Confirm your emergency access accounts and Conditional Access report-only mode before merging changes to `scopes/tenant/identity/`.

## B. Populate central scope values

Populate entries in the matching ignored file under `values/`. Keep the source template tokens in Git. Use consistent values for the shared `__TENANT_ID__` and `__COMPANY_CODE__` entries. [Central scope values](../values/README.md)

| Placeholder | File | Where to obtain the value |
| --- | --- | --- |
| `__TENANT_ID__` | tenant, test, prod | Entra tenant ID from `az account show --query tenantId -o tsv` after signing into the intended directory. |
| `__TEST_SUBSCRIPTION_ID__`, `__PROD_SUBSCRIPTION_ID__` | test, prod | The corresponding subscription ID from `az account list -o table`. |
| `__COMPANY_CODE__` | tenant, test, prod | Your approved short lowercase alphanumeric naming prefix. |
| `__COUNTRY_CODE__` | tenant | Your organization's two-letter country code for tenant configuration. |
| `__TENANT_COST_CENTER__`, `__TEST_COST_CENTER__`, `__PROD_COST_CENTER__` | tenant, test, prod | Your finance or chargeback identifier. |
| `__TENANT_OWNER_EMAIL__`, `__TEST_OWNER_EMAIL__`, `__PROD_OWNER_EMAIL__` | tenant, test, prod | The accountable team or service owner email address. |
| `__TEST_STATE_RG_NAME__`, `__TEST_STATE_STORAGE_ACCOUNT__`, `__TEST_STATE_CONTAINER_NAME__` | test | Existing or approved backend names in `global.state_backend`. |
| `__PROD_STATE_RG_NAME__`, `__PROD_STATE_STORAGE_ACCOUNT__`, `__PROD_STATE_CONTAINER_NAME__` | prod | Existing or approved backend names in `global.state_backend`. The tenant stacks use the prod backend. |
| `__TEST_BUDGET_ALERT_EMAIL__`, `__PROD_BUDGET_ALERT_EMAIL__` | test, prod | Monitored mailbox in `global.contacts.budget_alert_emails`. |
| `__TENANT_BREAK_GLASS_PRIMARY_UPN__`, `__TENANT_BREAK_GLASS_SECONDARY_UPN__` | tenant identity | UPNs of the designated emergency access accounts. |
| `__GITHUB_ORG__` | tenant | GitHub organization or owner from the repository URL. |
| `__GITHUB_REPO__` | tenant | Repository name from the repository URL. |
| `__TENANT_PROD_REVIEWER_USERNAME__` | tenant | GitHub login for an authorized production reviewer. |
| `__TEST_OFFICE_WORKER_IMAGE_DEFINITION_ID__` | test | ARM resource ID of the existing office-worker Compute Gallery image definition. |
| `__TEST_HEAVY_DEV_IMAGE_DEFINITION_ID__` | test | ARM resource ID of the existing heavy-dev Compute Gallery image definition. |
| `__TEST_CLOUD_PC_IMAGE_ID__`, `__PROD_CLOUD_PC_IMAGE_ID__` | test, prod | Enabled Windows 365 image ID from Intune or Microsoft Graph under `deviceManagement/virtualEndpoint/galleryImages`. |

Resolve the emergency account UPN placeholders and review the enabled tenant stacks independently. Use Entra group object IDs in `assigned_group_ids` and `assignment_group_ids`. For Microsoft-hosted Windows 365 networking, use an Entra join configuration with the supported `regionName` instead of an ANC ID. The region key controls Terraform naming and Azure resource locations. Graph policy placement follows the join configuration in `body`. [Microsoft Graph domain join configuration](https://learn.microsoft.com/en-us/graph/api/resources/cloudpcdomainjoinconfiguration?view=graph-rest-1.0).

## C. Roll out in three waves

For cost alerts before workload testing, set the budget alert mailbox in the scope values file and set `global.platform_management.budgets.enabled: true` in the environment's `platform/budgets.yaml`. Plan and apply **platform-ops** before enabling AVD or W365. The budget can run independently of the optional platform add-ons. An existing deployment identity needs the updated budget permissions from the custom role.

The default subscription budget is 500 monthly with actual-spend email alerts at 80% and 100%. Azure uses the subscription billing currency, so the default is EUR 500 on a euro-billed subscription. Budgets send notifications and Azure continues running resources after thresholds are reached. Review eligibility and cost visibility for the subscription before rollout. [Microsoft Cost Management budgets](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets).

Before Wave 1, run `bash scripts/verify-live-readiness.sh` from the repository root. It checks Azure CLI 2.30.0 or later, Terraform 1.9.5 or later, and reports unresolved placeholders with their YAML paths for enabled stacks and their shared settings. Disabled feature templates may retain placeholders. Deployment jobs validate the merged scope and stop on unresolved enabled-scope values before Terraform initialization. Pass `test` to check just the test rollout and its shared tenant settings. Use `all` or omit the argument to check all scopes. This is a local check of tool versions and configuration values. Azure authentication and permissions are exercised by the first live plan. [Azure CLI OIDC minimum](https://github.com/Azure/login/blob/master/README.md).

1. Enable the West Europe hub and spoke in `scopes/test/network/`. Review address ranges and resolve each `hub_ref`. Merge and wait for both peerings and baseline subnet NSGs. Check diagnostic delivery if you set `diagnostic_workspace_id`. A subnet with `route_via_firewall: true` requires a local firewall or an enabled referenced hub firewall. Validate next hops and firewall policy before onboarding hosts.
2. In `scopes/test/avd/`, enable the test AVD host pool, app group and workspace together. Set a valid future UTC registration expiration and review start-on-connect and scaling permissions for the Azure Virtual Desktop service principal. For optional session hosts, supply a subnet reference and `session_hosts.image_source` with either the Compute Gallery image version resource ID (`type: gallery`) or complete Marketplace coordinates (`type: marketplace`). For FSLogix, supply a globally unique Premium Files account name, share identity settings, an endpoint subnet reference, and a linked private DNS zone ID. Verify DNS, SMB, share permissions, profile creation and login with a pilot account. In `scopes/test/w365/`, enable W365 with a validated image and join configuration, then add the pilot group after checking the policy in Intune. Verify licensing, Cloud PC provisioning, and SSO.
3. Repeat the rollout using the corresponding files in `scopes/prod/`, with production IDs, CIDRs, and group assignments. Review the credential-free PR checks and the intended changes in YAML. The `prod-apply` gate controls access to the production job, which plans against main and applies that saved plan. Confirm successful runs and smoke-test both regions before expanding access.

## D. Operate the platform

### Add a region

Copy a disabled `northeurope` blueprint in the relevant environment YAML. Add the canonical location and unique short code under `tenant.naming_standards.region_short_codes` in `scopes/global.yaml` if needed. Choose nonoverlapping CIDRs. Domain resource groups and names use the region code and the tenant naming standards. Per-instance tags take precedence over environment and tenant tags.

Use `hub-1` or `pool-finance` for a same-region reference and `northeurope.hub-1` or `northeurope.pool-finance` for an explicit region. For session-host and FSLogix subnets, use `spoke-1.workload` and `spoke-1.storage_pe`, or add the explicit region as in `northeurope.spoke-1.storage_pe`. A deployment resolves the reference against the applied Network state. Azure requires a session-host NIC and its subnet to be in the same region. A private endpoint is created in the subnet's region.

### Enable optional platform services

In `platform/`, set `platform_ops.enabled: true` and select the features you need. Logging provisions a workspace and Key Vault. Data collection rules and Sentinel require logging. Defender pricing is subscription-wide. Guardrails require an explicit management-group ID and policy assignment permissions at that scope. Assign ownership of a management group to one Terraform state. Enterprise AI resolves its endpoint subnet and VNet from the Network state. Enable Azure OpenAI, individual model deployments, and Azure AI Search with their respective switches. Both services use Private Link and Microsoft Entra authentication. Search requires Basic or higher. Confirm model versions, quotas, and RAI policy availability before activation. An authorized identity with scoped role-assignment rights must deploy the optional OpenAI grantees.

Before enabling the corresponding services, register the required providers in the destination subscription and update the deployment identity's platform RBAC. Use `Microsoft.Security` for Defender, `Microsoft.SecurityInsights` for Sentinel, and `Microsoft.CognitiveServices` and `Microsoft.Search` for AI. Review plan changes for existing Defender plans, policy assignments, or Azure resources before taking ownership. Platform operations use their own `platform-ops.tfstate` key. [Azure resource provider namespaces](https://learn.microsoft.com/en-us/azure/azure-resource-manager/azure-services-resource-providers).

### Pin, publish, and roll back VM images

An image key identifies an existing Azure Compute Gallery image definition. Put the definition ARM ID in `compute_gallery.images.<key>.definition_id` in `services/shared-images/` and enable the catalog. Existing `avd.gallery_images` entries remain compatible. Set `session_hosts.image_source.type: gallery`, `gallery_image_key: office-worker` and `version: "1.0.2"` on the host pool. With `version: latest`, Terraform selects the latest eligible Gallery version. A Marketplace image uses `type: marketplace`, `publisher`, `offer`, `sku`, and `version`. [AzureRM Gallery version selection](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/data-sources/shared_image_version).

To publish and control eligibility in YAML, add a version below the definition:

```yaml
compute_gallery:
  enabled: true
  images:
    office-worker:
      definition_id: /subscriptions/.../resourceGroups/.../providers/Microsoft.Compute/galleries/.../images/...
      versions:
        "1.0.2":
          enabled: true
          managed_image_id: /subscriptions/.../resourceGroups/.../providers/Microsoft.Compute/images/...
          target_regions: [westeurope, northeurope]
          exclude_from_latest: true
```

Set `exclude_from_latest` on the managed publication. You can still select an excluded version explicitly. Publish in a separate apply before selecting `latest` so the version has replicated. The deployment identity needs write access to any gallery it manages. To roll back, set the host pool to the previously approved exact version, review the planned VM replacements, drain sessions, and apply in a maintenance window. Keep versions referenced by any deployed image source available. [AzureRM Gallery version resource](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/shared_image_version).

Entra join is the default and uses the two RDP properties shown in the YAML. For AD DS, set `session_hosts.join_type: active_directory` and provide `active_directory.domain_name`, `user`, optional `ou_path`, and `password_secret_id` as the ARM vault ID followed by `/secrets/<name>[/<version>]`. Grant the deployment identity Key Vault Secrets User at the appropriate secret scope and allow runner access to the vault endpoint. The subnet needs working AD DNS and domain controller reachability. Domain join runs before host-pool registration. Terraform state and saved plans include protected extension settings. [Microsoft domain join extension configuration](https://learn.microsoft.com/en-us/entra/identity/domain-services/join-windows-vm-template).

### Target one instance

In **Actions > Deploy greenfield domains > Run workflow**, select `environment=prod`, `domain=avd`, `resource_type=hostpools`, `target_key=westeurope.pool-finance`, and `operation=plan`. After review, dispatch the same selection from `main` with `operation=apply`. The production approval gates the job. That job runs Terraform with `-target=module.hostpools["westeurope.pool-finance"]` and applies the resulting saved plan in the same job. A manual workload target assumes Tier 1 has already been deployed. Use a full domain plan for dependent root resources such as peering, locks, scaling plans, and FSLogix, and reconcile with a full plan after targeting.

Existing slash-key states are recognized automatically. The workflow reads state and generates temporary `moved` declarations, which the normal saved plan records. Run a full domain plan for the first upgrade. Review moves and replacements before applying. Existing VNets can preserve their previous name segment by setting `name_segment: hubs` or `name_segment: spokes` on the corresponding YAML instance. Changes to instance keys represent removal and creation. Azure names and references that use the key follow it.

### Decommission and check drift

The **Drift Detection** workflow runs at 03:00 UTC and on manual dispatch from the default branch. After the first successful apply, run it manually to verify read-only OIDC access and the deployed state. A plan with differences adds a warning and a job summary. A plan error fails its job. See the [CI/CD guide](ci-cd-guide.md#nightly-drift-detection) for identity setup and coverage limits.

- Disable dependent workload instances first and confirm the apply before disabling network instances. For a locked network resource group, set all regional `delete_lock` flags to false and apply the lock removal in a separate change before requesting deletion.
- For W365, first set `assignment_group_ids: []` while keeping the policy enabled. Apply, verify the assignments have cleared, and migrate or deprovision affected Cloud PCs as required. Then set `enabled: false` and apply the full W365 plan. The Terraform destroy action clears assignments again before deleting the policy. If Graph reports the policy is in use, verify assignments and Cloud PC dependencies in Intune and retry after they clear. [Microsoft Graph policy deletion](https://learn.microsoft.com/en-us/graph/api/cloudpcprovisioningpolicy-delete?view=graph-rest-1.0).
- Check assignment drift directly with an authorized Graph session. The assignment action tracks the submitted payload in state. Use `az rest --method get --url "https://graph.microsoft.com/v1.0/deviceManagement/virtualEndpoint/provisioningPolicies/$policy_id?\$expand=assignments"` and compare the group IDs with YAML. Reconcile unexpected assignments through the approved W365 operations process. Run a full manual domain plan to check infrastructure drift. [Microsoft Graph get policy](https://learn.microsoft.com/en-us/graph/api/cloudpcprovisioningpolicy-get?view=graph-rest-1.0).
- For state recovery, pause deployments, identify the correct backend key, and compare the current blob and its versions. Restore a known-good version under change control, then run a full plan before resuming applies. Treat plan files and state as sensitive.
- For installations that used the retired numbered subscription roots, inventory their old state blobs and resources before upgrading. Preserve the last revision that defined those roots and explicitly migrate or decommission their resources. Removing Terraform source files leaves their remote state and resources in place. Avoid running both generations against the same resources.

### Local verification

```bash
set -euo pipefail
python -m pip install -r scripts/ci-requirements.txt
bash scripts/validate-domain-config.sh
python -m unittest discover -s scripts/tests -p 'test_*.py'
terraform fmt -check -recursive
for root in stacks/network stacks/avd stacks/w365 stacks/platform modules/network/isolated-hub \
            modules/avd/domain-avd-hostpool modules/w365/domain-w365-policy modules/avd/mw-fslogix; do
  terraform -chdir="$root" init -backend=false -input=false
  terraform -chdir="$root" validate
  terraform -chdir="$root" test
done
```

## Runner operational settings

Set environment defaults in `00-global.yaml` under `global.runner_defaults`.
Override a threshold for the pool under `platform_ops.github_vmss_runners`
in `platform/`. Defaults are five instances in test and fifteen in
production, a 15-minute queue threshold, a 30-day pinned-image age limit and
30 days of Log Analytics retention. The queue threshold alerts on waiting
jobs and leaves them queued. The initial five-instance Canary remains the
acceptance target in test.

The operational hardening verification covers 119 offline tests, comprising
70 Python tests and 49 Terraform mock tests.

The authenticated readiness gate checks the Gallery publication timestamp,
the referenced firewall policy and the configured Log Analytics table
retention. The discovery workflow performs configuration checks before Azure
login. See the [Canary runbook](runner-canary.md) for the egress and retention
inputs and the [permissions guide](security-and-permissions.md) for audit and
rotation setup.

## Network egress and the test spoke IP plan

Select a mode under `network.hubs.<region>.<name>.egress` or
`network.spokes.<region>.<name>.egress`.

| Mode | Required configuration and behavior |
| --- | --- |
| `none` | No dedicated egress resource. The local next-hop IP, firewall ID and NVA ID are null. |
| `nat_gateway` | Select `subnet_names`. Optional `prefix_length` defaults to 28. NAT associates a Standard Public IP Prefix with the selected local subnets. |
| `azure_firewall` | Set `azure_firewall.subnet_cidr` and `egress_fqdn_allowlist` with source CIDRs and FQDNs per rule. Select local `subnet_names` for UDRs. For Premium TLS inspection set `tls_inspection.identity_id` and `certificate_secret_id`, then enable `inspect_tls` on applicable rules. |
| `nva` | Set the vendor, dedicated subnet, workload source CIDRs, VM size, admin name and public SSH key. Set one pinned `image` or `image_id`. Provide `marketplace_plan` where required. Optional `ha.probe_port` selects two appliances and an internal Standard Load Balancer. |

The numbered bootstrap sequence is `00-bootstrap-all.sh` followed internally
by `01-setup-azure-backend.sh`, `02-setup-github-oidc.sh` and
`03-setup-github-repo.sh`. Run `04-setup-runner-rbac.sh` separately in the
authorized runner provisioning process.

For nonproduction scopes, `--prepare-authorization` and
`--continue-authorization` use the authenticated operator's native Azure and
GitHub authority. No repository-local approval artifact is required. Production
retains its independent, time-bound authorization artifact and comprehensive
evidence gate. Merged configuration is passed to `jq` on standard input,
avoiding native Windows command-line size limits.

The West Europe test Spoke 1 plan uses `10.10.2.0/24`. Verify the
currently applied VNet and endpoint subnets before activating the runner.

| Spoke 1 subnet | Address |
| --- | --- |
| `we-test-snet-identity` | `10.10.2.0/27` |
| `we-test-snet-frontend` | `10.10.2.32/27` |
| `we-test-snet-applayer` | `10.10.2.96/27` |
| `we-test-snet-backend` | `10.10.2.128/27` |
| `we-test-snet-storage-pe` | `10.10.2.224/27` |
| `we-test-snet-endpoints` | `10.10.2.160/27` |
| `we-test-snet-runners` | `10.10.2.192/27` |
| `we-test-snet-functions` | `10.10.2.64/27` |

| Spoke 2 subnet | Address |
| --- | --- |
| `we-test-snet-workload` | `10.10.4.64/27` |
| `we-test-snet-frontend` | `10.10.4.32/27` |
| `we-test-snet-applayer` | `10.10.4.96/27` |
| `we-test-snet-backend` | `10.10.4.128/27` |
| `we-test-snet-fslogix` | `10.10.4.160/27` |
| `we-test-snet-storage-pe` | `10.10.4.224/27` |

The managed Test Spoke 1 entry is disabled and its egress mode is `none`. Fill in
the external VNet and resource group references before the runner Canary.
Provision the extension subnets through the existing VNet owner. If moving
ownership into Terraform, import the existing network and resources under
an approved migration before enabling the managed entry, then remove its
external reference. Azure Firewall requires a free /26 or an appliance in
a separate hub. The reserved NVA /27 is for NVA mode.

The network and bootstrap verification passed 127 offline tests
(74 Python tests and 53 Terraform mock tests).

### Turn on a hub service and select it from a spoke

1. In `network/`, enable the target hub and the required `firewall`,
   `nat_gateway`, `nva` or `vpn_gateway` block. Keep unused blocks disabled.
   Use the CAF `<region>-<environment>-snet-<purpose>` keys for workload
   subnets. Existing subnet keys in state require a reviewed migration
   before renaming.
2. Set `egress_mode` in the enabled spoke and select workload subnets with
   `egress_subnet_keys`. NAT inherits the referenced hub profile and creates
   a Standard NAT gateway in the spoke's own VNet. For Azure Firewall or NVA,
   Terraform routes `0.0.0.0/0` to the chosen hub appliance. The separate
   legacy `egress` and `route_via_firewall` paths remain supported.
3. Populate the firewall FQDN source CIDRs for the actual workloads. Use
   Firewall Premium and a Key Vault certificate with scoped managed-identity
   access for TLS inspection. For an NVA, set the real Marketplace image,
   public management key and plan, accept vendor terms, and configure guest
   transit before switching traffic. HA uses the selected health probe.
4. For VPN, select a SKU supported by the target region. Configure S2S peer
   and connection resources separately. For certificate-based P2S, provide
   `vpn_gateway.p2s.address_space` and `root_certificates` (name to public
   certificate data). Set `use_remote_gateways: true` on a spoke that should
   use the transit gateway. Review overlap, routes and cost before apply.

## Roll out the Cloud PC host baseline

1. Review the existing tenant Intune and Windows 365 policies and export their
   assignments. Create or select the approved Settings Catalog profiles and
   use named profiles or existing policy IDs dedicated to this assignment workflow. Populate the
   tenant host configuration and its explicit target and exclusion groups.
   An Intune assign action sends the full assignment list for that profile.
2. Select the groups for each persona and each region in `w365/`.
   Provision the correct Windows 365 licenses through the referenced license
   groups. Keep licensed users and assignments disjoint across test and prod.
   Supply the image ID, reviewed UTC `image_published_at`, and the privileged
   license tier. Supply the Autopatch group ID for each enabled provisioning
   policy that uses Autopatch.
3. Confirm the tenant profiles are applied in Intune. Enable workload host
   configuration, steering and only the intended policies. Run
   `bash scripts/validate-domain-config.sh` locally. An authorized W365 job
   runs the Graph membership and license-group checks before apply. Review
   the plan and reject unintended removals or changes to existing policies.
4. On the approved pilot Cloud PCs, verify the Windows build and image age,
   Secure Boot and vTPM, host-encryption evidence, BitLocker XTS-AES-256,
   Credential Guard, Defender sensor onboarding, ASR enforcement and the
   assigned Autopatch ring. Verify timezone, language, clipboard, drive and
   USB restrictions, idle disconnect and log delivery to the configured
   workspace. Check a standard and a privileged user in each enabled
   region. Observe effective status after Intune sync before widening scope.

## Hybrid identity integration

Cloud-only is the default. With `join_type: entra_id`, session hosts and
Cloud PCs require no AD domain, OU or join secret. For an approved hybrid
rollout, enable the tenant `identity.hybrid_identity` contract in
`scopes/tenant/identity/` under the identity stack.
Choose `entra_connect_sync` or `cloud_sync` and verify that the selected
deployment synchronizes device objects in the target OU. Configure device
registration and domain-controller connectivity before enabling workloads.
[Microsoft Entra hybrid join](https://learn.microsoft.com/entra/identity/devices/how-to-hybrid-join)

- **AVD** uses `join_type: hybrid_ad` and the shared domain, OU, delegated
  join user and versioned Key Vault reference. Set the actual vault ARM ID.
  The VM extension reads protected settings through Azure's Key Vault
  integration. Omit the Cloud-only authentication flags from explicit
  custom RDP properties when switching to hybrid.
- **Windows 365** uses `join_type: hybrid_ad` and the UUID of an existing
  healthy hybrid Azure Network Connection. The ANC owns its domain
  credentials and OU settings. Confirm that those settings match the
  approved tenant contract and that the Cloud PC can reach AD DNS and
  domain controllers. [Windows 365 network deployment](https://learn.microsoft.com/en-us/windows-365/enterprise/windows-365-network-deployment-options)
- **FSLogix** uses the Azure Files identity mode selected in YAML. Verify
  share RBAC, NTFS permissions, private DNS and SMB with a pilot user.
  Validate the relevant Entra Kerberos or AD DS configuration before
  assigning profiles to users.

Before enabling session hosts, refresh the AVD registration-token expiry,
verify the Gallery version is Gen2 and check that the chosen regional VM SKU
supports Secure Boot, vTPM and host encryption. `Standard_B2s` is the
cost-oriented template size. Check availability and capacity for the actual
workload. The Standard SSD OS disk, Standard LRS Azure Files and
Standard LRS Gallery replication are explicit template defaults.
[Trusted Launch VM requirements](https://learn.microsoft.com/en-us/azure/virtual-machines/trusted-launch-faq)

## Hub identity, domain controllers, and routes

Select a managed hub and its identity subnet before enabling `dc-01`.
Supply a versioned VM administrator Key Vault URI and matching vault ARM ID.
Enable ARM template deployment on that vault and delegate
`Microsoft.KeyVault/vaults/deploy/action` at its scope. ARM resolves the
`secureString` parameter from the vault. Terraform receives the reference.
[ARM Key Vault parameters](https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/key-vault-parameter)

Review each `route_tables` plan for destination prefixes, next hops and
BGP route propagation. The default UDR examples are disabled. A
`VirtualAppliance` route needs a reachable IP, and the subnet can have only
one route table. Before adopting a route table already bound in Azure,
coordinate the import or reassociation with its owner.

Check the selected subscription and regional SKU capabilities before the
approved rollout.

```bash
for region in westeurope northeurope; do
  for sku in Standard_B2s Standard_D2s_v5; do
    az vm list-skus --resource-type virtualMachines --location "$region" \
      --size "$sku" --all \
      --query "[?name=='$sku'].{sku:name,restrictions:restrictions,capabilities:capabilities[?name=='HyperVGenerations'||name=='TrustedLaunchDisabled'||name=='EncryptionAtHostSupported']}" \
      --output json
  done
done
```

Require a result without a relevant subscription restriction, Generation
2 support, Trusted Launch support and `EncryptionAtHostSupported=True`.
[Azure Trusted Launch capability checks](https://learn.microsoft.com/en-us/azure/virtual-machines/trusted-launch-faq)

After provisioning, identify the attached LUN 0 in Windows, format and mount
it, and prepare NTDS, log and SYSVOL paths on that disk. In the approved
AD DS promotion step use `ad_ds_config.domain_name` and retrieve the DSRM
credential from its versioned secret URI. Check AD DNS, replication and
backups before pointing any workloads at the new DC.

### Named Intune 26H2 profiles

Use `existing_profile_id` for a reviewed Settings Catalog policy. With a
null ID, Terraform creates a policy named `profile_name` using the reviewed
`graph_settings` entries from a tenant export. The 26H2 release and
hardening fields record the desired contract. Match the Graph payload to
that contract before enabling creation. Configure the feature update in
the tenant's Intune feature update or Autopatch assignment and verify its
scope. The eight profiles and their assignments are disabled by default.
[Windows feature update policies](https://learn.microsoft.com/en-us/intune/device-updates/windows/configure-feature-update-policy)


Test West Europe uses `10.10.2.0/24` for `spoke-1` and `10.10.4.0/24` for the existing logical `spoke-2`. Before enabling either managed spoke on an existing deployment, reconcile Terraform addresses and physical subnet names against the current state and review the plan for replacements. The external spoke reference expects the configured CAF subnet names to exist in Azure.

## Production Gallery ownership

Platform Ops creates the production Gallery in three tiers. The container is in
`services/shared-images/compute-gallery.yaml`. Windows AVD definitions are in
`definitions/win11-avd.yaml`, and the Linux runner definition is in
`definitions/github-runner-ubuntu.yaml`. The image definition keys and
version keys are stable. Set the Gallery and selected definition to enabled
before publishing a version with a captured managed image ID and replica
regions. The runner stays dormant until its pinned version has been published.
AVD resolves the resulting definition from the production Gallery settings.
Test and existing external-definition configurations keep the legacy path.

## Production DNS and AVD egress

Use the [production DNS cutover and AVD egress checklist](go-live-checklist.md#production-dns-cutover-and-avd-egress).

Deployment authentication is federated OIDC. Runner Functions and VMSS use
managed identities for Azure access. GitHub App signing keys and webhook secrets
are separate application credentials resolved from Key Vault. The repository's
Conditional Access policies are in report-only mode. Check live sign-in policy
evaluation for runner and AVD identities before changing that mode.
