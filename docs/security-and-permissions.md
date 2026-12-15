# Identity and permissions

Keep the tenant and subscription OIDC identities scoped to their existing roots. Platform Ops requires Gallery write access only for enabled publications it owns. AVD requires access to read the deployed versions. [Foundation root and state mapping](deployment-guide.md#foundation-deployment-order)

Terraform authenticates with role-specific GitHub Actions federated identities. The tenant identities handle Entra and Intune. Each subscription PLAN, APPLY, and RG provisioner identity receives only its existing scoped roles. State access is granted separately on the corresponding container.

PR and PLAN do not evaluate Terraform plans against effective Azure Policy assignments, initiatives or exemptions. Terraform validation and repository security checks are not Azure Policy evaluation. Azure Resource Manager template preflight applies only to supported ARM templates and normally requires deployment permissions, so it is not enabled for the read-only PLAN identity. Live compliance scans evaluate existing resources rather than proposed Terraform changes. Azure Policy remains enforced by Azure for applicable resource requests during APPLY; plan-time policy compliance is indeterminate, and Azure may reject an apply. See [ARM preflight validation](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deploy-preflight) and [Azure Policy deny](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deny).

## GitHub OIDC subject isolation

The repository uses the repository customization endpoint with:

```json
{
  "use_default": false,
  "include_claim_keys": ["repo", "environment", "job_workflow_ref"]
}
```

This produces subjects scoped to the repository, protected environment, reusable workflow, and branch. A repository-wide switch changes every Actions token subject, so `00-bootstrap-all.sh` refuses to switch from the GitHub default while an existing tenant or PROD trust is missing. The bootstrap validates those trusts read-only before TEST mutation; it never repairs PROD during a TEST bootstrap. Any missing PROD or runner trust is an operator blocker and must be reconciled under separate explicit approval.

When GitHub immutable subjects are enabled, GitHub retains the owner and repository IDs in the `repo` segment of `sub` even with customized claims. Bootstrap then uses the exact immutable `repo:OWNER@OWNER-ID/REPO@REPO-ID:environment:ENVIRONMENT` subject and stores the workflow and branch restriction in an Entra flexible federated-credential claims expression. Repository IDs, environment, workflow reference, and audience remain exact-match requirements; the bootstrap does not use wildcard trust.

Replace tenant identity placeholders such as `__TENANT_BREAK_GLASS_PRIMARY_UPN__` in the tenant configuration. Resolve subscription groups and secret references using the matching `__TEST_...__` or `__PROD_...__` names. The shared role templates use `__BOOTSTRAP_SUBSCRIPTION_ID__` for the subscription selected at bootstrap.

Nonproduction bootstrap relies on the authenticated operator's native Azure and
GitHub authority. It directly validates the exact lock, deny-policy assignment,
 policy exemptions, RBAC definitions and assignments, and OIDC trust before
reconciliation. Comprehensive tenant-wide RBAC, Graph, PIM and State security
assessment remains a separate evidence-driven operation. Production keeps its
independent approval and assessment gates.

The subscription role grants workload-scoped role-assignment changes required by the implemented
AVD, W365, AI and Image Builder resources, plus read access to role definitions. Management lock
changes and resource-group deletion remain outside the regular operator role. Include inherited
grants and group membership when reviewing effective operator access. Pre-register resource
providers with subscription administrators when required.

The runner Control and Reaper receive separate roles at the VMSS scope. Use the protected runner administration workflow and a temporary destroy identity for the approved teardown. The [runner canary runbook](runner-canary.md) describes the scope, approval, and saved-plan checks.

For first provisioning, federate a separate short-lived grant to
`test-runner-initialize` or `prod-runner-initialize`. The provisioning role in
`bootstrap/runner-bootstrap-role.json` permits creation and publication. An
Azure CLI publication health check uses the Function host key in memory. Keep
the provisioning grant bounded to the approved window and dedicated app scopes
where the resource group can be pre-staged. An
administrator separately delegates `roleAssignments/write` with Azure
conditions for the approved runtime role definition IDs, service principals,
and exact target scopes. The regular operator receives neither delegation.
The initialize job checks the operator's inherited assignments before
provisioning and at the new resource group and VMSS before opening admission.

The subscription PLAN identity receives `CloudPC.Read.All`, and APPLY receives
`CloudPC.ReadWrite.All`, because each workload identity can execute the existing
W365 root and these operations are Graph-scoped rather than ARM-scoped.
`Group.Read.All` is added only when AVD or W365 configuration contains an
enabled use of a group-name field. RG_PROVISIONER and IMAGE_BUILD identities receive no
Graph permissions. `CloudPC.ReadWrite.All` is tenant-wide and cannot isolate
TEST from PROD within one tenant. Separate assignment groups
and policy names in a shared tenant, and use separate tenants when you require
isolation at the Graph authorization boundary. The tenant identities receive the
Graph roles used by Conditional Access, emergency-access group lookup, and Intune.

## Declarative PIM authorization

PIM resources are disabled by default and require both verified licensing and
a separate privileged execution authorization. The normal workload APPLY
identities do not receive PIM permissions.

PIM is not enabled through the routine identities. In the separately authorized
privileged path, PIM for Groups PLAN requires
`PrivilegedEligibilitySchedule.Read.AzureADGroup`,
`PrivilegedAssignmentSchedule.Read.AzureADGroup`, and
`RoleManagementPolicy.Read.AzureADGroup`. The isolated privileged identity requires
`PrivilegedEligibilitySchedule.ReadWrite.AzureADGroup`,
`PrivilegedAssignmentSchedule.ReadWrite.AzureADGroup`, and
`RoleManagementPolicy.ReadWrite.AzureADGroup`.

Directory-role eligibility requires `RoleEligibilitySchedule.Read.Directory`
plus `RoleManagement.Read.Directory` for role-template resolution in PLAN.
The privileged execution identity requires
`RoleEligibilitySchedule.ReadWrite.Directory` or
`RoleManagement.ReadWrite.Directory`. Time-limited active directory assignments
and directory-role policies use the Microsoft Graph v1.0 schedule-request and
role-management-policy endpoints through the pinned MSGraph provider. PLAN
requires `RoleAssignmentSchedule.Read.Directory` and
`RoleManagementPolicy.Read.Directory`; privileged execution additionally
requires `RoleAssignmentSchedule.ReadWrite.Directory` and
`RoleManagementPolicy.ReadWrite.Directory`.

Routine GitHub PLAN and APPLY jobs reject enabled PIM before Azure login. The
checked-in configuration is therefore usable only through a separately reviewed
privileged execution path with a distinct OIDC application, a protected
environment, minimum endpoint-specific Graph or ARM write permissions, and
effective-access evidence. That IAM and environment separation is the privilege
boundary; configuration flags and Terraform preconditions are validation only.
No routine tenant or workload PLAN or APPLY identity receives PIM read or write
permissions in this bootstrap.

Azure resource PIM is managed through ARM, not Microsoft Graph. The PLAN
identity requires read access to eligible and active schedule instances,
requests, role definitions, and role-management policies. The isolated
privileged identity requires write access to role eligibility and active
schedule requests, role-management policies, and the target role assignment
resources, scoped to only the configured management group, subscription,
resource group, or resource. Do not grant Owner, User Access Administrator,
Privileged Role Administrator, or equivalent subscription-wide standing access.

The ARM reads are `Microsoft.Authorization/roleDefinitions/read`,
`Microsoft.Authorization/roleAssignments/read`,
`Microsoft.Authorization/roleEligibilityScheduleInstances/read`,
`Microsoft.Authorization/roleAssignmentScheduleInstances/read`,
`Microsoft.Authorization/roleEligibilityScheduleRequests/read`,
`Microsoft.Authorization/roleAssignmentScheduleRequests/read`, and
`Microsoft.Authorization/roleManagementPolicies/read`. The approved privileged
identity additionally requires
`Microsoft.Authorization/roleEligibilityScheduleRequests/write`,
`Microsoft.Authorization/roleAssignmentScheduleRequests/write`, and
`Microsoft.Authorization/roleManagementPolicies/write` at the configured
scope. Entra directory and PIM-for-Groups writes additionally require an
appropriate directory role such as Privileged Role Administrator; Graph
application permissions alone are not the authorization boundary.

The pinned PIM policy resources support active-assignment,
eligible-activation, and eligible-assignment notification categories. Each
category is declarative; unknown categories are rejected.

All PIM configurations identify deployment-controlled principals and groups.
They reject assignments to the current deployment principal or a controlled
principal/group. This repository does not infer the full effective privilege
graph or use Terraform validation as an authorization boundary. Live PIM
execution requires a separately reviewed identity, effective-access evidence,
P2 or Entra ID Governance licensing, and explicit approval. Existing
permanent assignments are neither adopted nor converted automatically.
Directory policy updates manage the existing policy assigned to a resolved role;
removing the Terraform declaration intentionally does not reset that tenant
policy to an unknown prior value. Active assignment destruction submits an
explicit `adminRemove` schedule request so removal follows the Graph lifecycle.

PIM is dormant by default. Disabled blocks create no PIM resources and perform
no PIM discovery, licensing, permission, or policy validation beyond parsing
their explicit enable flag. Enabled blocks are independently validated, so a
PIM prerequisite blocks only the PIM-dependent work and not unrelated
domains.

Use required reviewers for production apply and for PR plan scopes that can assume deployment identities. Restrict apply scopes to trusted branches and protect main. Treat Terraform state and saved plans as sensitive, including session host registration tokens and generated credentials. Confirm emergency access and report-only policy behavior before enabling Conditional Access enforcement.

See the [deployment runbook](deployment-guide.md) for exact bootstrap commands and operating procedures.

## Runner Admin audit

Set `RUNNER_ADMIN_AUDIT_TABLE_URL` and `RUNNER_ADMIN_AUDIT_INGESTION_URL` in each
runner administration Environment. Use a dedicated table outside the pool
resource group and a dedicated Log Analytics DCR stream. Assign
`bootstrap/runner-admin-audit-role.json` at that table's exact scope to each
admin job identity. Assign Monitoring Metrics Publisher at the audit DCR.
Check inherited grants so these writers have insert/read only on the audit
table. Set up immutable archival of the Log Analytics evidence if retention
or compliance requirements mandate it. [Azure Storage data actions](https://learn.microsoft.com/en-us/azure/role-based-access-control/permissions/storage)

The DCR stream schema is all strings except `TimeGenerated` (datetime).
Include `EventId`, `Actor`, `TriggeringActor`, `Environment`, `Scope`, `Action`,
`TargetState`, `PlanHash`, `Phase`, `Outcome` and `WorkflowRun`. Authorized
actions append a begin record and an outcome record. Initialize and destroy
also record the exact validated plan hash before proceeding. An empty hash
indicates a stage without a saved plan. Use EventId to deduplicate ingestion
retries. GitHub approval and workflow history retain attempts that stop before
the job obtains Azure credentials.

## GitHub App and webhook rotation

1. Add a GitHub App private key while the current key is still valid. Store it
   as a versioned secret in Key Vault and set `github.secondary_signing_key_secret_uri`.
   Grant the Control and Reaper identities Secrets User on the exact new
   secret if the pool is already provisioned. The primary key is attempted
   first. Installation-token exchange retries with the secondary on a 401
   or an invalid primary PEM. Update any separate Initialize and Destroy
   App key references before revocation.
2. For webhook rotation, create a versioned secondary HMAC secret and set
   `github.webhook_secondary_secret_uri`. Grant Ingress access to that
   secret, deploy the dual configuration and confirm that both references
   resolve. Change the GitHub App webhook secret and verify a signed
   delivery reaches the same durable receipt path. Watch for 401 responses
   and confirm redelivery is idempotent.
3. Promote the new values to primary and keep the old versions as secondary
   through the observation window. Verify fresh installation tokens,
   webhook receipts and private runner jobs. Roll back to the old primary
   while it remains valid if verification fails. After the observation
   window, remove the old references and revoke the old credentials and
   scoped grants. Record the change without logging the credential material.

## Egress controls

Only Azure Firewall mode uses the GitHub and Azure FQDN policy comparison.
NAT provides source translation. Vendor NVA policy, routing, guest IP
forwarding, SNAT to the appliance NIC and HA health handling are deployment
acceptance checks. Verify image compatibility, Marketplace terms, routing
symmetry and the appliance policy before directing workload traffic to it.
`none` provisions no dedicated egress appliance and leaves connectivity
subject to the surrounding network.

Use a scoped identity grant for Firewall Premium certificate access and
Azure Firewall policy reads. Review TLS inspection exceptions and runner
trust stores before enabling per-rule TLS termination.
[AzureRM Firewall Policy](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/firewall_policy)

## Q1 baseline governance for Cloud PC policy steering

Keep changes to persona groups, licenses, images and tenant profile
assignments in the same approved rollout record. Maintain mutually
exclusive memberships continuously and rerun readiness after changing
memberships. Cloud PC exclusions are a validation gate. Apply exclusions
to source membership before assigning the group. Intune Settings Catalog
assignments use Graph's explicit exclusion targets. Inventory unmanaged
and legacy policies before changing any assignment list.
[Microsoft Graph Intune assignment targets](https://learn.microsoft.com/en-us/graph/utcm-intune-resources)

An admin must approve `GroupMember.Read.All` for the W365 deployment
identity to read transitive membership. The existing `CloudPC.ReadWrite.All`
role still governs Cloud PC writes. The tenant identity uses its Intune
configuration permissions to assign approved profiles. Keep the identities
separate. Record host posture evidence and the reviewed licensing tier before
production expansion. Disable or remove existing assignments only through
the separately approved offboarding process.

## Hybrid Identity Permissions and Cloud Kerberos Trust

Delegate the AVD domain-join account to the target OU. Give the account only
the permissions needed to create or reuse the intended computer objects.
For the new hybrid path, store a versioned Key Vault secret containing the
VM extension protected-settings JSON with its `Password` property. Set
`domain_join_vault_id` and `domain_join_secret_uri` to the same vault.
Configure the Azure VM deployment access to that vault and test the
network path and secret delivery on a pilot. The Terraform hybrid path
stores the reference, while the older `active_directory` path retains its
existing behavior.

Windows 365 uses the approved ANC and its own supported credential
configuration. Configure Windows Hello for Business Cloud Kerberos Trust
separately and verify that pilot users receive an on-premises TGT. Configure
Azure Files SMB authentication and share/file permissions independently.
Cloud Kerberos Trust and Azure Files Entra Kerberos have distinct setup and
validation requirements. Pilot acceptance includes hybrid registration,
SSO and successful FSLogix profile attach.
