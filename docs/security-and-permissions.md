# Identity and permissions

Terraform authenticates with three GitHub Actions federated identities. The tenant identity handles Entra and Intune. Each subscription identity receives the custom role in [azure-custom-role.json](../bootstrap/azure-custom-role.json) within its subscription. State access is granted separately with Storage Blob Data Contributor scoped to the corresponding container.

The subscription role grants read access to role assignments and role definitions. Use a separately authorized administrator for role assignment changes, management lock changes, and resource-group deletion. Include inherited grants and group membership when reviewing effective operator access. Pre-register resource providers with subscription administrators when required.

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

The test and production apps use Microsoft Graph `CloudPC.ReadWrite.All` for Windows 365. This permission is tenant-wide. Separate assignment groups and policy names in a shared tenant, and use separate tenants when you require isolation at the Graph authorization boundary. The tenant app needs the Graph roles used by Conditional Access, emergency access group lookup, and Intune.

Use required reviewers for production apply and for PR plan environments that can assume deployment identities. Restrict apply environments to trusted branches and protect main. Treat Terraform state and saved plans as sensitive, including session host registration tokens and generated credentials. Confirm emergency access and report-only policy behavior before enabling Conditional Access enforcement.

See the [deployment runbook](deployment-guide.md) for exact bootstrap commands and operating procedures.
