# CI and CD

| Workflow | Purpose |
| --- | --- |
| `ci-pr.yml` | YAML preflight, matrix tests, formatting, lint, validation and mocked Terraform tests |
| `deploy-domains.yml` | Domain discovery, advisory PR plans, main-branch applies and targeted dispatch |
| `domain-execute.yml` | Environment-gated OIDC, backend setup, Terraform plan and saved-plan apply |
| `deploy-tenant.yml`, `deploy-stack.yml` | Ordered tenant deployment called by the foundation workflow |
| `plan-stack.yml` | Advisory previews for numbered tenant stacks |
| `drift-detection.yml` | Scheduled read-only drift plans for enabled tenant, test, and prod stacks |
| `security-scan.yml` | Repository security checks |

A YAML change selects the affected domains, including instances being removed or disabled. Changes to tenant naming standards select all domains. A changed domain file selects its domain. A changed subscription global file selects enabled domains in that environment. Enabling, changing or disabling the subscription budget also selects Platform Ops. The tenant global file selects enabled tenant stacks and subscription domains. Identity and Intune files select their own tenant stack. When both tiers are selected, workloads wait for Network. Targeted workload dispatches assume Network is already deployed and operate in just the selected domain.

PR plans are advisory. Production applies require review in `prod-apply`, then compute a fresh saved plan against main. The Terraform job applies that file. Per-domain concurrency and backend blob locking serialize changes to each state.

See the [deployment runbook](deployment-guide.md) for workflow inputs, authentication, approval gates, and operations.


## Nightly drift detection

The workflow runs at 03:00 UTC and accepts manual dispatch from the default branch. It enumerates enabled roots using the same tenant and domain matrix tools as deployment. It uses the deployed backend keys and runs `terraform plan -detailed-exitcode -lock=false`. Exit code 2 writes a warning and a job summary. It can mean out-of-band drift or desired changes pending apply. Other nonzero exit codes fail the job. Avoid interpreting a drift run concurrent with a deployment as a stable result. [Terraform Azure backend](https://developer.hashicorp.com/terraform/language/backend/azurerm).

Create separate Entra applications and GitHub environments for drift:

| GitHub environment | Repository variable | Read access |
| --- | --- | --- |
| `tenant-drift` | `AZURE_TENANT_DRIFT_CLIENT_ID` | Storage Blob Data Reader on the shared state container and Microsoft Graph application roles `Policy.Read.All` and `Group.Read.All` |
| `test-drift` | `AZURE_TEST_DRIFT_CLIENT_ID` | Azure Reader for the test subscription, Storage Blob Data Reader on its state container, and `CloudPC.Read.All` when W365 is enabled |
| `prod-drift` | `AZURE_PROD_DRIFT_CLIENT_ID` | Azure Reader for the prod subscription, Storage Blob Data Reader on its state container, and `CloudPC.Read.All` when W365 is enabled |

Bind each application to its GitHub environment through the federated subject `repo:<org>/<repo>:environment:<scope>-drift` and restrict the GitHub environment to the default branch. Grant admin consent for the listed Microsoft Graph application permissions. Scope any extra read permissions to configured data sources, such as a management group for policy assignments or the AD join secret for AVD. State read access can expose sensitive values. Keep the drift identities separate from deployment identities. [Conditional Access Graph permissions](https://learn.microsoft.com/en-us/graph/api/conditionalaccessroot-list-policies?view=graph-rest-1.0). [Cloud PC Graph permissions](https://learn.microsoft.com/en-us/graph/api/virtualendpoint-list-provisioningpolicies?view=graph-rest-1.0).

Run the first drift check after the state blobs exist. A missing state or inaccessible data source can prevent a read-only plan. Drift coverage follows provider refresh behavior. The Intune templates use write-time provisioners and W365 assignment actions track the submitted payload, so review those remote objects separately in Intune or Graph.

Before Wave 1, run `bash scripts/verify-live-readiness.sh` to check local tool versions and unresolved placeholders. Deployment discovery runs the same check after checkout and Terraform installation. A failed check prevents matrix discovery, plans and applies. See the [deployment runbook](deployment-guide.md) for scope selection and the rollout sequence.
