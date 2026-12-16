# Go-live checklist

See the [placeholder inventory](placeholder-inventory.md) and [granular CI/CD rollout guide](ci-cd-rollout-guide.md).

Roll out one phase in test before approving the equivalent change in prod. Keep optional resources at `enabled: false` until their phase is approved. The baseline for those optional resources is 0.00 EUR. Existing services, bootstrap infrastructure, and retained data can incur charges.

## Runtime validation blocker - GitHub branch protection

- [ ] **BLOCKED:** GitHub reports that `main` is not protected. The existing
  workflows require `github.ref_protected == true`; do not weaken or bypass that
  guard.
- [ ] For the temporary single-maintainer model, TEST PLAN/APPLY may run from
  `main` without GitHub branch protection only through `workflow_dispatch`.
  Push-triggered work, tenant operations, PROD, State initialization, resource
  group provisioning and runner administration remain protected and blocked.
  The exception resolves only registered TEST bindings, identities and
  environments, so `ci-success`, OIDC identity separation, explicit TEST
  Environment approval, State integrity and encrypted/attested PLAN validation
  remain mandatory. CODEOWNERS and independent approval remain waived only for
  this development/TEST phase.
- [ ] Production remains blocked. Before production enablement, restore the
  independent reviewer and CODEOWNERS requirements, keep administrators under
  the rule, and verify that TEST/prod use distinct authorization identities and
  protected environments.
- [ ] After explicit approval, the owner may run the existing command:

  ```bash
  bash bootstrap/03-setup-github-repo.sh \
    -o "$TARGET_ORG" -r "$TARGET_REPOSITORY" --configure-governance
  ```

  Confirm the protection read-back shows `main` as protected, then resume the
  previously authorized read-only TEST PLAN. Do not repeat architecture or
  offline validation.

## 1. Resolve target inputs

- [ ] Run the stage preflight against the proposed YAML before approval. Stages `00` and `01` use `tenant`. Stages `02` through `05` use `test` or `prod`. Use `all` to check every stage in the selected scope.

```bash
bash scripts/check-go-live-readiness.sh --scope tenant --stage 00
bash scripts/check-go-live-readiness.sh --scope test --stage 03
AI_RESOURCE_GROUP=rg-openai AI_ACCOUNT=example-openai \
  bash scripts/check-go-live-readiness.sh --scope test --stage 03 --live-azure
```

The default check reads the merged YAML and reports unresolved placeholders under active blocks. To verify a deployment file, run the same command with `--require-values`. Add `--values-file /path/to/file.yaml` to select an explicit input. [Central scope values](../values/README.md) Include the proposed `enabled: true` switches in the copy under review to check inputs for the upcoming activation. The live option reads provider registration for the selected stages and checks the Stage 03 VM SKUs, account model catalog, and regional quota for the configured model candidates, including dormant candidates. Use an existing OpenAI account in the configured subscription and primary region. A `[FAIL]` exits with status 1. A `[WARN]` records a skipped check or a limit on what the available information establishes. [Regional quota and capacity](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/quota)

- [ ] Confirm the subscription, tenant, deployment identity, backend container, and expected state key for each run.
- [ ] Populate the matching ignored values file for every selected feature. Run `bash scripts/validate-domain-config.sh --scope <scope>` before Terraform initialization. Leave dormant entries empty.
- [ ] Commit identifiers and secret references only. Store secret values in Key Vault and keep Terraform state, backups, and saved plans out of Git.

| Scope | Inputs to collect |
| --- | --- |
| Tenant and subscriptions | `__TENANT_ID__`, `__TEST_SUBSCRIPTION_ID__`, `__PROD_SUBSCRIPTION_ID__`, company and country codes, cost center, owner, budget mailbox, GitHub owner and repo, production reviewer, and emergency access UPNs |
| State backend | Use `__TEST_STATE_RG_NAME__`, `__TEST_STATE_STORAGE_ACCOUNT__`, and `__TEST_STATE_CONTAINER_NAME__` for test. Use `__PROD_STATE_RG_NAME__`, `__PROD_STATE_STORAGE_ACCOUNT__`, and `__PROD_STATE_CONTAINER_NAME__` for prod. Map any handoff labeled `__TFSTATE_STORAGE_ACCOUNT__` to `global.state_backend.storage_account_name`. Tenant uses the production backend. |
| Entra groups | Confirm Intune assignment and exclusion object IDs, AVD regional groups, W365 provisioning and user-settings assignments, Autopatch and license groups, `__TEST_OPENAI_USERS_GROUP_ID__`, `__PROD_OPENAI_USERS_GROUP_ID__`, and Search reader IDs in `search_index_reader_principal_ids`. Verify transitive W365 membership and license eligibility for each persona. |
| VM and hybrid identity | Provide `__TEST_VM_ADMIN_PASSWORD_SECRET_URI__`, `__TEST_VM_ADMIN_PASSWORD_VAULT_ID__`, and `__TEST_AD_DSRM_PASSWORD_SECRET_URI__` for test as applicable. For prod, use `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__`, `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__`, and `__PROD_AD_DSRM_PASSWORD_SECRET_URI__`. Resolve `__TENANT_ONPREM_AD_DOMAIN_FQDN__`, `__TENANT_AD_OU_PATH__`, `__TENANT_AD_DOMAIN_JOIN_USER__`, `__TENANT_AD_DOMAIN_JOIN_VAULT_ID__`, and `__TENANT_AD_DOMAIN_JOIN_SECRET_URI__` for tenant hybrid join. Supply the existing hybrid ANC UUID for W365 hybrid join. |
| Intune and Defender | Verify the target profile IDs for adoption, reviewed Graph settings, and workspace ARM ID. If the approved Defender onboarding process requires an MDE onboarding blob, record its versioned Key Vault URI in the protected change record and verify access. The templates expose a Defender profile reference and Graph settings. |
| Network and runner | Resolve external spoke names and resource groups, approved NVA Marketplace coordinates and SSH public key, DNS and subnet references, runner Gallery definition and version, GitHub App identifiers, and Key Vault references when the runner or NVA is selected. |
| Images and workloads | Resolve Gallery definitions and managed image IDs, W365 standard and privileged image IDs and freshness metadata, FSLogix storage and private DNS details, and AVD registration-token expiry. |

Use `rg --only-matching --no-filename '__[A-Z][A-Z0-9_]+__' scopes | sort -u` to enumerate tokens in the checkout. Review explicit `null` and empty-list inputs for the selected features as well. [Deployment guide](deployment-guide.md)

## 2. Verify regional capabilities and quota

Run these read-only commands during the authorized rollout using the approved subscription IDs. Record the output for the change. Check the production `Standard_D2s_v5` candidate before selecting it. The dormant YAML uses `Standard_B2s` in both scopes.

```bash
for region in westeurope northeurope; do
  for scope in test prod; do
    if [[ "$scope" == test ]]; then
      subscription="$TEST_SUBSCRIPTION_ID"
      sku=Standard_B2s
    else
      subscription="$PROD_SUBSCRIPTION_ID"
      sku=Standard_D2s_v5
    fi

    az vm list-skus --subscription "$subscription" --location "$region" \
      --resource-type virtualMachines --size "$sku" --all \
      --query "[?name=='$sku'].{sku:name,family:family,zones:locationInfo[].zones,restrictions:restrictions,security:capabilities[?name=='HyperVGenerations'||name=='TrustedLaunchDisabled'||name=='EncryptionAtHostSupported']}" \
      --output json
    az vm list-usage --subscription "$subscription" --location "$region" --output table
  done
done
```

Require a returned SKU, Gen2 support, Trusted Launch eligibility, `EncryptionAtHostSupported=True`, sufficient regional and VM-family vCPU quota, and no restriction for the selected zone. Check Secure Boot and vTPM in the VM plan. Keep test `dc-01` disabled if zone 1 cannot meet the approved design. [Trusted Launch SKU checks](https://learn.microsoft.com/en-us/azure/virtual-machines/trusted-launch-faq)

For OpenAI, use a pre-existing account in the candidate region for the account model catalog. Set `AI_SUBSCRIPTION_ID`, `AI_RESOURCE_GROUP`, and `AI_ACCOUNT` for that account. Use the subscription-level usage command for the regional TPM ledger. Review the exact model version and deployment SKU alongside remaining quota. Capacity and quotas are evaluated independently.

```bash
az cognitiveservices account show --subscription "$AI_SUBSCRIPTION_ID" \
  --resource-group "$AI_RESOURCE_GROUP" --name "$AI_ACCOUNT" --query location --output tsv
az cognitiveservices account list-models --subscription "$AI_SUBSCRIPTION_ID" \
  --resource-group "$AI_RESOURCE_GROUP" --name "$AI_ACCOUNT" \
  --query "[?name=='gpt-4o-mini'||name=='text-embedding-3-large'].{model:name,version:version,skus:skus[].name}" \
  --output json

for region in westeurope northeurope swedencentral; do
  az cognitiveservices usage list --subscription "$AI_SUBSCRIPTION_ID" --location "$region" \
    --query "[?contains(name.value, 'gpt-4o-mini') || contains(name.value, 'text-embedding-3-large')].{quota:name.localizedValue,current:currentValue,limit:limit,unit:unit}" \
    --output table
done
```

If a candidate region has no account, use the Foundry model catalog and capacity view before approving any resource creation. Verify that the selected region is represented in the repository naming and Network endpoint references. Keep AI disabled until its model version, capacity, and Private Link target are approved. [Account model catalog](https://learn.microsoft.com/en-us/cli/azure/cognitiveservices/account#az-cognitiveservices-account-list-models), [Regional quota and capacity](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/quota)

## 3. Review state and deletion protection before apply

| Terraform root | State key |
| --- | --- |
| `identity` | `identity-identity-sec.tfstate` |
| `endpoint` | `01-tenant-intune-mgmt.tfstate` |
| `network` | `greenfield/network.tfstate` |
| `platform` | `greenfield/platform-ops.tfstate` |
| `avd` | `greenfield/avd.tfstate` |
| `w365` | `greenfield/w365.tfstate` |

For the four subscription roots, test inserts `test/` after `greenfield/`. Check these six boundaries before planning or transferring ownership.

1. In the correctly initialized AVD and Platform Ops roots, list image versions with `terraform state list 'azurerm_shared_image_version.published'`. Match the full Azure resource IDs and image version keys to the approved shared catalog. Legacy versions owned by `avd.gallery_images` stay with AVD.
2. If a shared version is still in AVD state, pause automation for both roots. In the approved maintenance window, pull both states into an access-controlled temporary directory outside Git, securely retain the originals, and create separate working copies. Verify the destination address is absent and the destination configuration declares the image version.
3. From a scratch directory using the local backend, run the authorized state-only move against the working copies. Replace the example addresses with the confirmed source and target keys. Review the dry run before repeating the command without `-dry-run`.

   ```bash
   terraform state mv -dry-run -state="$STATE_DIR/avd.work.tfstate" \
     -state-out="$STATE_DIR/platform.work.tfstate" \
     'azurerm_shared_image_version.published["office-worker/1.0.2"]' \
     'azurerm_shared_image_version.published["office-worker/1.0.2"]'
   ```

4. Confirm both working copies have the expected ownership and the original Azure ID. With writers still paused, push each working copy to its matching initialized backend. Stop on any failure, preserve both originals, and reconcile the actual state of both backends before retrying. Use the normal lineage and serial checks. Verify both plans show no deletion or recreation of the moved image. Keep `prevent_destroy` in AVD throughout this transfer. Any proposal to lift protection for an intentional legacy deletion requires a separate approval after this check.
5. Also inspect Network for legacy `module.virtual_machines` instances. Transfer them to Platform Ops under the approved state-only procedure before planning Network. [Deployment cutover](deployment-guide.md#windows-vm-state-cutover), [Terraform state refactoring](https://developer.hashicorp.com/terraform/language/state/refactor)

## 4. Activate in phases

| Phase | Enable and verify |
| --- | --- |
| 1. Tenant core and endpoints | Review emergency access and Conditional Access report-only results in `identity` using `tenant/identity/`. In `endpoint`, use the eight `tenant/endpoint/` profiles with `profile_name` and 26H2 targeting. Verify Graph settings and assignments in the target tenant before creating or adopting profiles. |
| 2. Connectivity | Apply `network` from the recursive `network/` layout. Confirm hub and spoke reachability, explicit UDR appliance next-hop IPs, and one route table per subnet. Follow the [production DNS cutover and AVD egress checklist](#production-dns-cutover-and-avd-egress). |
| 3. Platform Ops and Gallery | Apply `platform` using `platform/`, `services/shared-images/`, `services/compute/`, and `services/ai-services/`. Enable logging and diagnostics before services that depend on them. Verify shared image ownership, replication, and version availability. Check runner health separately when selected. |
| 3. Identity VMs | Verify the managed West Europe Spoke 1 identity subnet before enabling the VMs. Test `dc-01` uses `10.10.2.4` in `10.10.2.0/27`, zone `"1"`, with auto-shutdown enabled. Prod `dc-01` and `dc-02` use `10.10.2.4` and `10.10.2.5` in `10.10.2.0/27`, zones `"1"` and `"2"`, and run continuously. Verify static NICs, Trusted Launch, host encryption, and an uncached `None` AD DS disk. Promote DCs under the approved identity procedure. Check AD DNS and replication before verifying Entra Connect sync with a pilot identity. |
| 3. Private AI | Use `services/ai-services/` and its regional OpenAI and Search fragments. Keep public network access and local authentication false on both services. Verify DNS resolution, endpoint approval, scoped OpenAI and Search roles, managed identity, and Search diagnostics. Enable configured models individually after quota approval. |
| 4. End-user workloads | Apply `avd` from `avd/`. Pilot host join, registration, FSLogix profile persistence, and the `workdays-standard` scaling plan. Apply `w365` from `w365/`. Check provisioning, group exclusions, license coverage, and user settings before expanding the pilot. |

Before each apply, review the plan for the approved scope, security flags, cost, and any replacement or delete. Stop on unexpected changes and resume only after the plan is reconciled.

## Production DNS cutover and AVD egress

### Prerequisites

- In `scopes/prod/network/network.yaml`, resolve `__PROD_CENTRAL_DNS_RESOURCE_GROUP__` to the existing group that owns the Private Link zones. Set `network.central_private_dns.subscription_ref` to `platform` for `global.subscription_id` (`__PROD_SUBSCRIPTION_ID__`) or to `connectivity` for `network.connectivity.subscription_id`. For connectivity, add the latter setting with the owning subscription UUID. The subscription IDs must be concrete and nonzero.
- Confirm that the existing zones in `network.private_dns_zone_catalog` and `central_private_dns.additional_zone_names` are present. The Network deployment identity needs permission to manage links in the owning group and to link the target VNets. Endpoint deployment identities need permission to join the corresponding zones. Confirm target VNet links or custom DNS forwarding before enabling workloads. [Private DNS virtual network links](https://learn.microsoft.com/en-us/azure/dns/private-dns-virtual-network-links)
- Keep central DNS and dependent workloads disabled until ownership and migration have been reviewed. Reconcile existing links before adding equivalent links. When enabling the managed configuration, verify that each Private Link link has `registrationEnabled: false` and that endpoint DNS zone groups reference the intended central zone IDs. [Private Endpoint DNS troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/azure/private-link/troubleshoot-private-endpoint-dns-resolution)

### Read-only inventory and cleanup

Set the shell variables to the subscriptions, resource groups, and endpoint name under review. The DNS subscription can differ from the endpoint subscription. These commands list configuration without changing it. [Private DNS A-record CLI reference](https://learn.microsoft.com/en-us/cli/azure/network/private-dns/record-set/a) [Private Endpoint DNS zone-group CLI reference](https://learn.microsoft.com/en-us/cli/azure/network/private-endpoint/dns-zone-group)

```bash
set -euo pipefail
: "${DNS_SUBSCRIPTION_ID:?}" "${DNS_RESOURCE_GROUP:?}"
: "${WORKLOAD_SUBSCRIPTION_ID:?}" "${ENDPOINT_RESOURCE_GROUP:?}" "${ENDPOINT_NAME:?}"

zones=$(az network private-dns zone list --subscription "$DNS_SUBSCRIPTION_ID" \
  --resource-group "$DNS_RESOURCE_GROUP" --query "[?starts_with(name, 'privatelink')].name" -o tsv)
while IFS= read -r zone; do
  [[ -n "$zone" ]] || continue
  printf '\nZone %s\n' "$zone"
  az network private-dns record-set a list --subscription "$DNS_SUBSCRIPTION_ID" \
    --resource-group "$DNS_RESOURCE_GROUP" --zone-name "$zone" -o json
  az network private-dns link vnet list --subscription "$DNS_SUBSCRIPTION_ID" \
    --resource-group "$DNS_RESOURCE_GROUP" --zone-name "$zone" \
    --query '[].{name:name,vnet:virtualNetwork.id,autoRegistration:registrationEnabled}' -o table
done <<< "$zones"

az network private-endpoint dns-zone-group list --subscription "$WORKLOAD_SUBSCRIPTION_ID" \
  --resource-group "$ENDPOINT_RESOURCE_GROUP" --endpoint-name "$ENDPOINT_NAME" -o json
```

1. Save the inventory in the approved change record. Compare record sets with endpoint-owned entries and compare VNet links with the active VNet inventory. Flag manual wildcard (`*`) and apex (`@`) records, records pointing at the Azure platform resolver (`168.63.129.16`), unexpected auto-registration, and links to decommissioned VNets. A record name alone does not establish ownership.
2. Review the exact record and link IDs with the owning team. Remove only confirmed obsolete records and links through the owning configuration and approved change. Preserve endpoint-owned records. For still-active spokes, prepare the replacement link or forwarding path and a rollback before removing the old path. Review the plan for duplicate links and replacement of existing zones.
3. Verify service FQDN resolution and TLS from each affected spoke before and after switching. For custom DNS, verify forwarding to the Private Resolver. Confirm endpoint-specific private IPs and DNS zone-group IDs, then retire only the legacy links that have no remaining clients.

### AVD egress gate

When `route-no-internet` drops the default route (`0.0.0.0/0` to `None`), verify an approved Azure Firewall, NVA, or proxy path from the session-host subnet. Confirm effective routes and NSG rules, then test outbound access to `WindowsVirtualDesktop` and `AzureMonitor` on TCP 443, Entra ID sign-in on TCP 443, and Windows activation at `azkms.core.windows.net` on TCP 1688. If using relayed RDP, verify UDP 3478 for `WindowsVirtualDesktop`. Confirm that the egress solution supports the required protocols and review the full endpoint list before host registration. Service-tag NSG allowances alone do not establish a route. [AVD required endpoints](https://learn.microsoft.com/en-us/azure/virtual-desktop/required-fqdn-endpoint)

## 5. Repository change policy

- Use ASCII English in every tracked text and code file. Begin each environment YAML file with a four-line scope, stack, and purpose banner. Use numbered three-line section headings with blank lines between logical blocks. Omit comments that only list a mapping's child keys.
- Give every YAML leaf an inline `# Purpose | Options: ...` comment. List concrete SKUs, exact ranges, or enums when the field has a closed set. For open inputs, document the accepted ID, URI, CIDR, or name format and any scope constraints. Keep unknown required target inputs in the matching `__TENANT_...__`, `__TEST_...__`, or `__PROD_...__` form.
- Keep optional resources disabled by default. Use the lowest-cost SKU that meets the documented requirements for a feature. The dormant defaults keep Standard firewall for deny-mode threat intelligence and VpnGw1AZ for the zone-capable VPN design. Validate regional availability and current pricing before activation. [Firewall tiers](https://learn.microsoft.com/en-us/azure/networking/design-guide/azure-firewall), [VPN gateway SKUs](https://learn.microsoft.com/en-us/azure/vpn-gateway/about-gateway-skus)
- Keep subscription directory trees aligned. Define each leaf path once across sibling fragments. Preserve all six roots and backend keys. Document any resource ownership transfer and obtain approval before changing state.
- Before merging, run the repository ASCII and YAML checks, YAML preflight, Bash syntax checks, `terraform fmt -check -recursive`, `terraform validate` for all six roots, the full Python and mocked Terraform suites, and `git diff --check`.
