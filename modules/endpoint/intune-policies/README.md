# modules/endpoint/intune-policies

Manages JSON-defined Intune configuration (compliance policy, update ring,
security baseline, and Windows 365 provisioning policy) through the
`microsoft/msgraph` provider. Assignments are declared by template and
resolved to included and excluded group IDs by the endpoint stack.

This module has no `azurerm_*` resources - Intune configuration lives
entirely in Microsoft Graph (`deviceManagement/*`), outside Azure Resource
Manager scope.

See `stacks/endpoint/main.tf` for the calling convention, and
`templates/*.json` / `templates/update-ring-w365.json.tpl` for the
payloads managed through each Graph endpoint.
