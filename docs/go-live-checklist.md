# Go-live checklist

Roll out one phase in test before approving the equivalent change in prod. Keep optional resources at `enabled: false` until their phase is approved. The baseline for those optional resources is 0.00 EUR. Existing services, bootstrap infrastructure, and retained data can incur charges.

## 1. Resolve target inputs

- [ ] Run the stage preflight against the proposed YAML before approval. Stages `00` and `01` use `tenant`. Stages `02` through `05` use `test` or `prod`. Use `all` to check every stage in the selected scope.

```bash
bash scripts/check-go-live-readiness.sh --scope tenant --stage 00
bash scripts/check-go-live-readiness.sh --scope test --stage 03
AI_RESOURCE_GROUP=rg-openai AI_ACCOUNT=example-openai \
  bash scripts/check-go-live-readiness.sh --scope test --stage 03 --live-azure
```

The default check reads the YAML and reports unresolved placeholders under active blocks. Include the proposed `enabled: true` switches in the copy under review to check inputs for the upcoming activation. The live option reads provider registration for the selected stages and checks the Stage 03 VM SKUs, account model catalog, and regional quota for the configured model candidates, including dormant candidates. Use an existing OpenAI account in the configured subscription and primary region. A `[FAIL]` exits with status 1. A `[WARN]` records a skipped check or a limit on what the available information establishes. [Regional quota and capacity](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/quota)

- [ ] Confirm the subscription, tenant, deployment identity, backend container, and expected state key for each run.
- [ ] Resolve every placeholder used by the selected features. Check enabled settings and required global metadata with `RUNNER_READINESS_CONFIG_ONLY=true bash scripts/verify-live-readiness.sh <scope>`. Retain placeholders for dormant features.
- [ ] Commit identifiers and secret references only. Store secret values in Key Vault and keep Terraform state, backups, and saved plans out of Git.

| Scope | Inputs to collect |
| --- | --- |
| Tenant and subscriptions | `__TENANT_ID__`, `__TEST_SUBSCRIPTION_ID__`, `__PROD_SUBSCRIPTION_ID__`, company and country codes, cost center, owner, budget mailbox, GitHub owner and repo, production reviewer, and emergency access UPNs |
| State backend | `__STATE_RG_NAME__`, `__STATE_STORAGE_ACCOUNT__`, and `__STATE_CONTAINER_NAME__`. Map any handoff labeled `__TFSTATE_STORAGE_ACCOUNT__` to `global.state_backend.storage_account_name`. Tenant uses the production backend. |
| Entra groups | Confirm Intune assignment and exclusion object IDs, AVD regional groups, W365 provisioning and user-settings assignments, Autopatch and license groups, `__OPENAI_USERS_GROUP_ID__`, and Search reader IDs in `search_index_reader_principal_ids`. Verify transitive W365 membership and license eligibility for each persona. |
| VM and hybrid identity | Provide `__VM_ADMIN_PASSWORD_SECRET_URI__`, `__VM_ADMIN_PASSWORD_VAULT_ID__`, and `__AD_DSRM_PASSWORD_SECRET_URI__` as applicable. For hybrid join, replace the AD domain, OU, delegated join UPN, join vault ID, and versioned join URI. Supply the existing hybrid ANC UUID for W365 hybrid join. |
| Intune and Defender | Verify the target profile IDs for adoption, reviewed Graph settings, and workspace ARM ID. If the approved Defender onboarding process requires an MDE onboarding blob, record its versioned Key Vault URI in the protected change record and verify access. The templates expose a Defender profile reference and Graph settings. |
| Network and runner | Resolve external spoke names and resource groups, approved NVA Marketplace coordinates and SSH public key, DNS and subnet references, runner Gallery definition and version, GitHub App identifiers, and Key Vault references when the runner or NVA is selected. |
| Images and workloads | Resolve Gallery definitions and managed image IDs, W365 standard and privileged image IDs and freshness metadata, FSLogix storage and private DNS details, and AVD registration-token expiry. |

Use `rg --only-matching --no-filename '__[A-Z][A-Z0-9_]+__' environments | sort -u` to enumerate tokens in the checkout. Review explicit `null` and empty-list inputs for the selected features as well. [Deployment guide](deployment-guide.md)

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
| `00-tenant-identity-sec` | `00-tenant-identity-sec.tfstate` |
| `01-tenant-intune-mgmt` | `01-tenant-intune-mgmt.tfstate` |
| `02-network` | `greenfield/network.tfstate` |
| `03-platform-ops` | `greenfield/platform-ops.tfstate` |
| `04-avd` | `greenfield/avd.tfstate` |
| `05-w365` | `greenfield/w365.tfstate` |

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
| 1. Tenant core and endpoints | Review emergency access and Conditional Access report-only results in `00-tenant-identity-sec` using `tenant/00-identity-security/`. In `01-tenant-intune-mgmt`, use the eight `tenant/01-intune-endpoints/` profiles with `profile_name` and 26H2 targeting. Verify Graph settings and assignments in the target tenant before creating or adopting profiles. |
| 2. Connectivity | Apply `02-network` from `01-network/00-egress-profiles.yaml` through `05-nat-vpn-gateways.yaml`. Confirm hub and spoke reachability, explicit UDR appliance next-hop IPs, and one route table per subnet. Review the DNS suffix inventory for `privatelink.openai.azure.com`, `privatelink.cognitiveservices.azure.com`, and `privatelink.search.windows.net`. Verify DNS forwarding and links without duplicating zones managed by Platform Ops. |
| 3. Platform Ops and Gallery | Apply `03-platform-ops` using `02-platform-ops/`, `03-shared-images/`, `04-compute-vms/`, and `05-ai-services/`. Enable logging and diagnostics before services that depend on them. Verify shared image ownership, replication, and version availability. Check runner health separately when selected. |
| 3. Identity VMs | Verify zone `"1"` and IP `10.10.5.4` for test `dc-01` and keep test auto-shutdown enabled. Prod `dc-01` and `dc-02` use zones `"1"` and `"2"` with IPs `10.40.5.4` and `10.40.5.5` and run continuously. Verify static NICs, Trusted Launch, host encryption, and an uncached `None` AD DS disk. Promote DCs under the approved identity procedure. Check AD DNS and replication before verifying Entra Connect sync with a pilot identity. |
| 3. Private AI | Use `00-azure-openai.yaml`, `01-openai-deployments.yaml`, and `02-azure-ai-search.yaml`. Keep public network access and local authentication false on both services. Verify DNS resolution, endpoint approval, scoped OpenAI and Search roles, managed identity, and Search diagnostics. Enable `gpt-4o-mini` and `text-embedding-3-large` individually after quota approval. |
| 4. End-user workloads | Apply `04-avd` from `06-avd/`. Pilot host join, registration, FSLogix profile persistence, and the `workdays-standard` scaling plan. Apply `05-w365` from `07-w365/`. Check provisioning, group exclusions, license coverage, and user settings before expanding the pilot. |

Before each apply, review the plan for the approved scope, security flags, cost, and any replacement or delete. Stop on unexpected changes and resume only after the plan is reconciled.

## 5. Repository change policy

- Use ASCII English in every tracked text and code file. Begin each environment YAML file with a four-line scope, stack, and purpose banner. Use numbered three-line section headings with blank lines between logical blocks. Omit comments that only list a mapping's child keys.
- Give every YAML leaf an inline `# Purpose | Options: ...` comment. List concrete SKUs, exact ranges, or enums when the field has a closed set. For open inputs, document the accepted ID, URI, CIDR, or name format and any scope constraints. Keep unknown required target inputs in `__PLACEHOLDER__` form.
- Keep optional resources disabled by default. Use the lowest-cost SKU that meets the documented requirements for a feature. The dormant defaults keep Standard firewall for deny-mode threat intelligence and VpnGw1AZ for the zone-capable VPN design. Validate regional availability and current pricing before activation. [Firewall tiers](https://learn.microsoft.com/en-us/azure/networking/design-guide/azure-firewall), [VPN gateway SKUs](https://learn.microsoft.com/en-us/azure/vpn-gateway/about-gateway-skus)
- Keep subscription directory trees aligned. Define each leaf path once across sibling fragments. Preserve all six roots and backend keys. Document any resource ownership transfer and obtain approval before changing state.
- Before merging, run the repository ASCII and YAML checks, YAML preflight, Bash syntax checks, `terraform fmt -check -recursive`, `terraform validate` for all six roots, the full Python and mocked Terraform suites, and `git diff --check`.
