# modules/01-intune/ep-intune-policies

Pushes JSON-defined Intune configuration (compliance policy, update ring,
security baseline, Windows 365 provisioning policy) to Microsoft Graph via
`az rest`. Extracted from the former `projects/04-intune-endpoint-mgmt`
(now `stacks/01-intune`) project so the Graph-push logic is a
reusable building block that
`stacks/01-intune` (and any future stack needing the same pattern)
can call with its own `environments/<environment>.yaml`-sourced
parameters.

This module has no `azurerm_*` resources - Intune configuration lives
entirely in Microsoft Graph (`deviceManagement/*`), outside Azure Resource
Manager scope. The caller's CD pipeline OIDC login still leaves the `az`
CLI authenticated for the `az rest` calls here.

See `stacks/01-intune/main.tf` for the calling convention, and
`templates/*.json` / `templates/update-ring-w365.json.tpl` for the
payloads pushed to each Graph endpoint.
