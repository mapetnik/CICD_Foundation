# Security invariants and deployment prerequisites

## Enforced invariants

- Only registered, enabled scopes and canonical domains resolve.
- Registry domain dependencies, State keys, State prefixes, and production
  security profile are validated as baseline contract values.
- YAML is ASCII, mapping-only, duplicate-key checked, recursively merged, and
  rejects duplicate leaf paths and symbolic links in target domains.
- Protected identifiers are supplied from ignored values files or protected CI
  injection. Tracked operator values, literal tenant/subscription IDs, unsafe
  placeholders in enabled objects, and cross-scope placeholders are rejected.
- State is separated by root and scope. Consumers use remote-State outputs,
  not direct access to producer State or resource addresses.
- Execution requires protected `main`, a protected ref, the first run attempt,
  expected repository identity, expected OIDC subject, and the configured
  cutover flag.
- PLAN artifacts are encrypted and attested. APPLY verifies the producing
  artifact before authentication and is gated by the configured environment.
- Routine PLAN and APPLY identities reject enabled PIM paths.
- AVD and Windows 365 require an active eligible private runner pool. Runner
  administration, drain, and destroy have separate approval and plan guards.

## Permissions and remaining prerequisites

The bootstrap operator needs the authority necessary to create and configure
the remote backend, OIDC applications/federated credentials, Azure role
assignments, Microsoft Graph consent where used, and GitHub repository
environments, variables, secrets, and reviewers. Those actions are not
performed by a normal workload PLAN or APPLY.

Before enabling a resource, the service owner must provide all referenced
Azure resources and permissions: subscriptions, resource groups where
applicable, network and private DNS topology, Key Vault secret URIs and access,
managed identities, image availability, quotas, service registrations,
provider-specific consent, and approved cost controls. Validate regional SKU
availability and cross-subscription access before approval.

For production, configure distinct plan and apply environments with review
requirements. Test permits self review according to the registry; production
does not. Do not lower these controls by editing configuration fragments.

## State and retirement safety

State bindings are not a resource lifecycle switch. Do not delete State,
change a backend key, or remove a producer output to retire a resource. First
retire consumers, apply and verify their plans, then retire the producer. Any
State migration needs explicit authorization, backups, a documented mapping,
and reviewed plans on both sides of the boundary.
