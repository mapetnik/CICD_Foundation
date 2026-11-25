# Runner Canary in `test`

Follow this runbook only after Phase 3B is authorized and the protected
administration path is available. Use an
isolated test pool and disposable jobs with no production credentials.

The regular Terraform operator no longer manages role assignments, locks, or
resource-group deletion. Existing W365/FSLogix role assignments and network
lock creation or removal require the separately authorized administrator path.
For an already bootstrapped subscription, the administrator can update the
existing role definition without creating a new GitHub application using
`bash bootstrap/02-setup-github-oidc.sh --target test -s <subscription-id> --harden-role-only`.
Verify inherited RBAC separately. Provision the runner runtime role definitions
and assign the Control and Reaper roles at the VMSS scope using
`bash bootstrap/04-setup-runner-rbac.sh <vmss-id> <control-object-id> <reaper-object-id>`.
That command creates the Destroy role definition without granting it.

## Authorized first provisioning

1. Provision the shared prerequisites in their existing states before enabling
   the runner in reviewed target configuration. These include the Network and
   private DNS outputs, the Gallery version, the Platform Ops workspace and
   budget, the external admission table and lease blob, the logs DCR, and the
   Key Vault and dedicated GitHub App. Configure the App webhook for
   `/api/github/workflow-job` on the derived ingress hostname.
2. Configure `test-runner-initialize` or `prod-runner-initialize` with required
   reviewers, prevention of self-review and disabled administrator bypass.
   Bind a separate `RUNNER_INITIALIZE_CLIENT_ID` to that Environment. Set
   `RUNNER_ADMIN_TENANT_ID` and `RUNNER_ADMIN_SUBSCRIPTION_ID` to the target.
   Give the independent admin runner network access to the private SCM names,
   private state and external journal, Key Vault, and GitHub APIs.
3. An authorized administrator registers
   `bootstrap/runner-bootstrap-role.json` with the subscription placeholder
   resolved, grants it for the execution window and pre-registers the Azure
   providers. Give the temporary identity state access for Platform Ops and
   read access to the Network state. Grant journal table data contribution,
   lease blob contribution, read access to only the App-key secret, and
   visibility of inherited operator assignments and group memberships.
   Apply the separately documented subnet, DNS and Gallery grants at their
   owning scopes where necessary.
4. Prepare the runtime Compute role IDs with
   `bash bootstrap/04-setup-runner-rbac.sh --definitions-only "$RUNNER_VMSS_ID"`.
   Use the full planned VMSS resource ID. Delegate assignment writes using
   Azure RBAC conditions for those role IDs and the required built-in data
   roles, restricted to service principals and narrowly scoped targets. Use
   the dedicated resource group and exact external journal, lease, secrets
   and DCR scopes as the assignment targets. Where the group does not exist
   yet, an administrator can pre-stage the empty group and import it into the
   existing Platform Ops state under a separately approved change, or grant a
   time-limited subscription delegation constrained to the approved role
   IDs. Keep such a subscription delegation under administrator supervision.
5. Set Environment variable `RUNNER_INITIALIZE_SETTINGS` to a JSON object
   with `group` (dedicated group name), `operator_object_id`,
   `compute_role_ids` (the two IDs from step 4), `journal_table_id`,
   `lease_container_id`, `logs_dcr_id`, `imds_signer_bundle_sha256` and `secrets` with `vault_id` and
   `app_key_uri`. Use ARM IDs for scopes and a Key Vault HTTPS secret URI.
   Set `RUNNER_IMDS_SIGNER_BUNDLE_B64` to the approved base64-encoded public
   PEM certificates, pin the decoded bytes in the SHA-256 setting, and set
   the runtime path to `/home/site/wwwroot/azure-imds-signers.pem`.
6. Dispatch `initialize` on protected main and obtain Environment approval.
   The job validates readiness and applies only the dedicated saved plan.
   It verifies separately delegated runtime grants against the created
   managed identities, checks the source ZIP SHA-256 at each submission, and
   publishes all three apps via Flex OneDeploy. Azure builds the dependencies
   and commits the resulting package to each configured private deployment
   container. The SHA-256 identifies the reproducible source ZIP.
   [Flex package deployment](https://learn.microsoft.com/en-us/azure/azure-functions/deployment-zip-push)
   The receipt table uses the ARM management plane so the private storage
   account can keep Shared Key disabled. The AzureRM 4.81 table resource
   uses Shared Key to manage table ACLs.
   [AzureRM table implementation](https://github.com/hashicorp/terraform-provider-azurerm/blob/v4.81.0/internal/services/storage/storage_table_resource.go#L230-L245)
7. Confirm the triggers, operator role audit, protection lock, and zero Azure
   and GitHub inventory. The job creates the journal entry last. A suspended
   initial pool uses `drained` with `suspension_requested: true`. If a step
   fails before admission is created, inspect the dedicated resources and
   rerun the approved workflow after addressing the failure. If an admission
   entry exists, use the authorized recovery path. Revoke the temporary
   provisioning and assignment grants after the approved window.

Set `RUNNER_TEST_VMSS_ID` to the complete Azure resource ID of the isolated
test Uniform VMSS. The following read-only snapshot records the capacity and
the identities of all surviving instances:

```bash
snapshot_runner_pool() {
  local capacity
  capacity=$(az rest --method get \
    --url "https://management.azure.com${RUNNER_TEST_VMSS_ID}?api-version=2025-04-01" \
    --query sku.capacity -o tsv) || return
  printf 'capacity=%s\n' "$capacity"
  az vmss list-instances --ids "$RUNNER_TEST_VMSS_ID" \
    --query '[].{instanceId:instanceId,vmId:vmId,provisioningState:provisioningState}' -o json
}
snapshot_runner_pool
```

1. Start five concurrent test jobs. Record each GitHub job ID, runner ID, VMSS
   instance ID and Azure VM ID once all five assignments are confirmed.
2. Release one job at a time and let the runtime perform cleanup. Capture a
   snapshot after each completed ARM operation. Require capacity and instance
   counts to converge to `4`, `3`, `2`, `1` and `0`. Verify that the
   surviving VM IDs are unchanged and that no replacements appear within the
   observation window. Replay a completion during the second deletion.
3. From the independent administration path, run the ordinary Terraform plan
   at each stable count. Inspect its saved plan JSON privately. Require no
   capacity update, VMSS replacement or deletion. Do not apply the plans.
4. Inventory effective Azure RBAC at the test VMSS, runner resource group,
   subscription and management group. Include inherited assignments and
   transitive membership. Capture the principal IDs and active elevations.
5. In a disposable scope, verify that each runtime identity can perform its
   authorized single-instance cleanup. Reaper must be refused a capacity
   write. Regular OIDC must be refused privileged role assignment, role
   definition mutation, removal of a protection lock, and parent VMSS or
   resource-group deletion. The two runtime identities must also be refused
   parent VMSS and resource-group deletion. Treat unexpected authorization
   as failure and stop the run. Use existing disposable resources for the
   negative probes so that a missing resource cannot masquerade as a denial.

Record operation IDs, action, principal, scope and observed result. Abort the
Canary on any survivor mismatch or unexpected privilege. Keep all Phase 3B
evidence in the designated test environment.

## Additional acceptance checks

- Exercise the protected default-branch route in both environments. Verify that
  the group names are `cicd-foundation-test` and `cicd-foundation-prod`. Disabled
  and suspended configurations select the hosted route. Confirm private state
  access separately through the independent admin path.
- Use an approved Azure IMDS signer bundle and the expected Entra principal,
  tenant and audience. Try a modified signed payload, stale and replayed
  challenges, and a valid document from another VM. None may return JIT.
- Record a drain while a job is active. Require admission to close immediately,
  an alarm on timeout and continued cleanup until Azure and GitHub both report
  an empty pool. Require an independently approved saved plan hash before
  removing the protection lock or activating the temporary destroy identity.
- Check the Workbook and alert action group against ingested `FunctionAppLogs`.
  Verify that the VM bootstrap sends its listener exit status through the
  private Control endpoint with a fresh IMDS attestation, and that Control
  records a successful Logs Ingestion response before deleting the instance.

## Authorized destroy

Use the independent admin runner group. Configure required reviewers and
prevent self-review on both `test-runner-destroy` and `prod-runner-destroy`.
Disable environment bypass for administrators. The workflow also checks
the recorded approval for the matching Environment before Azure login.
Federate `RUNNER_DESTROY_CLIENT_ID` only to the matching Environment.
The Azure administrator grants `Runner-Pool-Destroy` at the dedicated
runner group for the approved execution window. The workflow does not
grant itself roles. Grant separately scoped state, journal, lease, and
GitHub App key access. The RBAC audit also needs visibility of the
regular operator's effective assignment hierarchy.

Set the Environment's `RUNNER_DESTROY_SETTINGS` JSON object to the keys
listed in `scripts/runner-destroy.py`. Use the same
`RUNNER_ADMIN_STATE_TABLE_URL` and `RUNNER_POOL_LEASE_URL` in the Control
and Reaper settings. Keep both in storage outside the runner resource
group. The GitHub App must be dedicated to the pool. Configure an
organization-controlled HTTPS parking endpoint that discards webhook
payloads without logging them.

1. Use the admin workflow to start a drain and observe it to `drained`.
2. Commit `enabled: false` while retaining shared Platform Ops settings.
3. Dispatch `destroy` on protected main and obtain Environment approval.
   The executor rechecks Azure and GitHub, validates the full saved plan
   and binds its hash to the external journal. Terraform deletes the
   management lock first through the dependency graph, then applies the
   remaining changes from that same plan.
4. Verify the group is absent, the GitHub App webhook is parked, and the
   external journal says `destroyed`. Inspect the regular-operator RBAC
   audit and revoke the short-duration destroy grant when done.
   Have the administrator remove the deleted Function principals' assignments
   on the external journal, lease, secrets and DCR scopes.

If execution stops after `destroy-approved`, retain the journal. Inspect
the actual Azure and GitHub state before recovery. A different plan hash
cannot reuse the saved approval.

## Subscription, DNS and cost inputs

Select a DNS profile subscription explicitly in `01-network/`. The example uses
test. For prod, use `__PROD_CONNECTIVITY_SUBSCRIPTION_ID__`. Use
`platform` for zones owned by `global.subscription_id` or `connectivity`
for zones owned by `network.connectivity.subscription_id`.

```yaml
network:
  connectivity:
    subscription_id: "__TEST_CONNECTIVITY_SUBSCRIPTION_ID__"
  private_dns_zones:
    runner:
      subscription_ref: connectivity
      resource_group_name: rg-shared-dns
```

In `02-platform-ops/` set `github_vmss_runners.network.private_dns_zone_ref:
runner`. The Network stack publishes the four canonical zone IDs for
`blob`, `queue`, `table` and `sites`. Platform Ops consumes its outputs
through the existing Network state. A connectivity hub and DNS can live
in another subscription. Keep the workload spoke and runner NICs in the
Platform Ops subscription. Use an existing peered workload spoke if it
is owned elsewhere in the configuration. List its name, resource group
and subnet names under `network.external_runner_spokes`, keyed by
`spokes.region.name`. This exports references and does not create peering.

Set `platform_ops.subscription_budget.enabled: true`. Supply its mailboxes in
`global.contacts.budget_alert_emails` in `00-global.yaml`. Maintain
`cost_center` and `owner` in `global.tags` and the region in `global.location`.
Keep the subscription budget configured when deactivating
the pool so its shared alerting survives the runner destroy.

Configure `github_vmss_runners.monitoring.vm_sku_hourly_eur` with the test
subscription's agreed SKU rate. The Workbook multiplies observed VMSS
instance-minutes by the hourly rate divided by 60. It uses actual ARM
inventory samples and excludes gaps longer than five minutes. Compare
the estimate with Azure Cost Management during the canary.

`bash bootstrap/04-setup-runner-rbac.sh --describe-topology test` reports
Cross-Subscription targets before role provisioning. Use `Private DNS
Zone Contributor` on remote zones and `Reader` on the referenced Gallery
image definition or version. Publish cross-subscription Gallery versions
in the Gallery subscription first. Local validation checks references
and prerequisites. Effective Azure permissions and lock behaviour are
Phase 3B checks.

Runner VMs deny all inbound connections at the NIC NSG. Guest initialization
masks the SSH service and socket. The VMSS model contains only public key
material required by AzureRM. Terraform neither creates nor stores a private
key for runner login.

## Operational hardening checks

- Select `network.egress_profile_ref` in runner configuration. In the matching
  `network.runner_egress_profiles` entry set `firewall_policy_id` and
  `rule_collection_group`. Configure HTTPS application rules with the runner
  subnet CIDR as source and the declared FQDNs as destinations. For external
  spokes also set `firewall_id` so readiness can check the live subnet route.
  Keep private Key Vault, Storage and Function DNS on private endpoint paths.
  Azure Blob public FQDNs in the GitHub category cover GitHub-hosted artifacts.
  Check effective policies, inherited rules, DNS CNAMEs and representative
  connectivity from the canary subnet. [GitHub runner communication](https://docs.github.com/en/actions/reference/runners/self-hosted-runners#communication)
- Set `monitoring.workspace_id`, `monitoring.diagnostics_table` and
  `monitoring.admin_audit_table`. The workspace owner sets the chosen
  `log_retention_days` on the diagnosis and audit tables and on
  `FunctionAppLogs`. Readiness verifies table retention without updating the
  shared workspace. Compare the DCR destinations with those tables during
  the Canary.
- Verify the Gallery version publication date and replace a stale pin before
  activation. Queue a disposable job long enough to cross
  `job_queue_timeout_minutes` and verify the alert and subsequent recovery.
  [Azure Compute Gallery version metadata](https://learn.microsoft.com/en-us/rest/api/compute/gallery-image-versions/get?view=rest-compute-2025-04-01)
- Exercise the [key rotation procedure](security-and-permissions.md#github-app-and-webhook-rotation)
  while the test pool is active. Compare each authorized admin operation's
  external audit rows and Log Analytics events by EventId. For initialize and
  destroy match the plan event hashes to the authorized saved plans.
