# Identity and permissions

Terraform authenticates with three GitHub Actions federated identities. The tenant identity handles Entra and Intune. Each subscription identity receives the custom role in [azure-custom-role.json](../bootstrap/azure-custom-role.json) within its subscription. State access is granted separately with Storage Blob Data Contributor scoped to the corresponding container.

The subscription role permits Terraform to manage app-group and share access assignments. Review its role assignment permissions before granting it and restrict delegated roles and scopes where your organization permits. Pre-register resource providers with subscription administrators when required.

The test and production apps use Microsoft Graph `CloudPC.ReadWrite.All` for Windows 365. This permission is tenant-wide. Separate assignment groups and policy names in a shared tenant, and use separate tenants when you require isolation at the Graph authorization boundary. The tenant app needs the Graph roles used by Conditional Access, emergency access group lookup, and Intune.

Use required reviewers for production apply and for PR plan environments that can assume deployment identities. Restrict apply environments to trusted branches and protect main. Treat Terraform state and saved plans as sensitive, including session host registration tokens and generated credentials. Confirm emergency access and report-only policy behavior before enabling Conditional Access enforcement.

See the [deployment runbook](deployment-guide.md) for exact bootstrap commands and operating procedures.
