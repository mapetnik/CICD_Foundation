# Placeholder inventory

This inventory covers environment fragments and bootstrap templates.
Copy the matching example under `values/` to maintain the ignored scope file.
Rows under `scopes/<scope>/` define that scope's example key inventory.
Bootstrap-only inputs belong to the bootstrap procedures.
See the [central scope values guide](../values/README.md) for schema and protected CI injection.
Always-for-stage entries include shared configuration and bootstrap inputs needed when running the corresponding procedure.
Regenerate with `python scripts/placeholder_inventory.py > docs/placeholder-inventory.md` using an ASCII shell.

## Global / Tenant

### Stage 00 - Tenant Identity and Security

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__COMPANY_CODE__` | `scopes/tenant/env.yaml` | `global.company_code` | Tenant Identity and Security / 00 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__COUNTRY_CODE__` | `scopes/tenant/env.yaml` | `global.country_code` | Tenant Identity and Security / 00 | Always for Stage | ISO 3166-1 alpha-2 code, e.g. US |
| `__GITHUB_ORG__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.org` | Tenant Identity and Security / 00 | Always for Stage | GitHub organization login, e.g. contoso |
| `__GITHUB_REPO__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.repo` | Tenant Identity and Security / 00 | Always for Stage | GitHub repository name, e.g. foundation |
| `__TENANT_AD_DOMAIN_JOIN_SECRET_URI__` | `scopes/tenant/identity/hybrid-identity.yaml` | `stacks.identity.identity.hybrid_identity.domain_join_secret_uri` | Tenant Identity and Security / 00 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TENANT_AD_DOMAIN_JOIN_USER__` | `scopes/tenant/identity/hybrid-identity.yaml` | `stacks.identity.identity.hybrid_identity.domain_join_user` | Tenant Identity and Security / 00 | Only when enabled: true | Delegated domain join UPN, e.g. joiner@corp.example.org |
| `__TENANT_AD_DOMAIN_JOIN_VAULT_ID__` | `scopes/tenant/identity/hybrid-identity.yaml` | `stacks.identity.identity.hybrid_identity.domain_join_vault_id` | Tenant Identity and Security / 00 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__TENANT_AD_OU_PATH__` | `scopes/tenant/identity/hybrid-identity.yaml` | `stacks.identity.identity.hybrid_identity.default_ou_path` | Tenant Identity and Security / 00 | Only when enabled: true | LDAP distinguished name, e.g. OU=Devices,DC=corp,DC=example,DC=org |
| `__TENANT_BREAK_GLASS_PRIMARY_UPN__` | `scopes/tenant/security/break-glass.yaml` | `stacks.security.break_glass_accounts.0` | Tenant Identity and Security / 00 | Only when enabled: true | Entra principal name, e.g. emergency@example.org |
| `__TENANT_BREAK_GLASS_SECONDARY_UPN__` | `scopes/tenant/security/break-glass.yaml` | `stacks.security.break_glass_accounts.1` | Tenant Identity and Security / 00 | Only when enabled: true | Entra principal name, e.g. emergency@example.org |
| `__TENANT_COST_CENTER__` | `scopes/tenant/env.yaml` | `global.tags.cost_center` | Tenant Identity and Security / 00 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TENANT_ID__` | `scopes/tenant/env.yaml` | `global.tenant_id` | Tenant Identity and Security / 00 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TENANT_ONPREM_AD_DOMAIN_FQDN__` | `scopes/tenant/identity/hybrid-identity.yaml` | `stacks.identity.identity.hybrid_identity.ad_domain_name` | Tenant Identity and Security / 00 | Only when enabled: true | Fully qualified DNS name, e.g. corp.example.org |
| `__TENANT_OWNER_EMAIL__` | `scopes/tenant/env.yaml` | `global.tags.owner` | Tenant Identity and Security / 00 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TENANT_PROD_REVIEWER_USERNAME__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.prod_reviewers.0` | Tenant Identity and Security / 00 | Always for Stage | GitHub user login, e.g. release-reviewer |
| `__TENANT_TEST_REVIEWER_USERNAME__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.test_reviewers.0` | Tenant Identity and Security / 00 | Always for Stage | GitHub user login, e.g. release-reviewer |

### Stage 01 - Tenant Intune

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__COMPANY_CODE__` | `scopes/tenant/env.yaml` | `global.company_code` | Tenant Intune / 01 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__COUNTRY_CODE__` | `scopes/tenant/env.yaml` | `global.country_code` | Tenant Intune / 01 | Always for Stage | ISO 3166-1 alpha-2 code, e.g. US |
| `__GITHUB_ORG__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.org` | Tenant Intune / 01 | Always for Stage | GitHub organization login, e.g. contoso |
| `__GITHUB_REPO__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.repo` | Tenant Intune / 01 | Always for Stage | GitHub repository name, e.g. foundation |
| `__TENANT_BREAK_GLASS_PRIMARY_UPN__` | `scopes/tenant/security/break-glass.yaml` | `stacks.security.break_glass_accounts.0` | Tenant Intune / 01 | Only when enabled: true | Entra principal name, e.g. emergency@example.org |
| `__TENANT_BREAK_GLASS_SECONDARY_UPN__` | `scopes/tenant/security/break-glass.yaml` | `stacks.security.break_glass_accounts.1` | Tenant Intune / 01 | Only when enabled: true | Entra principal name, e.g. emergency@example.org |
| `__TENANT_CENTRAL_LOG_ANALYTICS_WORKSPACE_ID__` | `scopes/tenant/endpoint/security-baselines-26h2.yaml` | `stacks.endpoint.host_configuration.log_analytics_workspace_id` | Tenant Intune / 01 | Only when enabled: true | Workspace ARM ID ending in Microsoft.OperationalInsights/workspaces/law-example |
| `__TENANT_COST_CENTER__` | `scopes/tenant/env.yaml` | `global.tags.cost_center` | Tenant Intune / 01 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TENANT_ID__` | `scopes/tenant/env.yaml` | `global.tenant_id` | Tenant Intune / 01 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TENANT_OWNER_EMAIL__` | `scopes/tenant/env.yaml` | `global.tags.owner` | Tenant Intune / 01 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TENANT_PROD_REVIEWER_USERNAME__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.prod_reviewers.0` | Tenant Intune / 01 | Always for Stage | GitHub user login, e.g. release-reviewer |
| `__TENANT_TEST_REVIEWER_USERNAME__` | `scopes/tenant/env.yaml` | `global.bootstrap.github.test_reviewers.0` | Tenant Intune / 01 | Always for Stage | GitHub user login, e.g. release-reviewer |

### Stage 02 - Network

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 03 - Platform Ops

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 04 - AVD

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 05 - Windows 365

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/00-bootstrap-all.sh` | `Script or comment` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/02-setup-github-oidc.sh` | `Script or comment` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/azure-custom-role.json` | `AssignableScopes.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/resource-group-provisioner-role.json` | `AssignableScopes.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-admin-audit-role.json` | `AssignableScopes.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/runner-bootstrap-role.json` | `AssignableScopes.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__BOOTSTRAP_SUBSCRIPTION_ID__` | `bootstrap/state-writer-role.json` | `AssignableScopes.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

## Test

### Stage 02 - Network

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/test/env.yaml` | `global.company_code` | Network / 02 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__TENANT_ID__` | `scopes/test/env.yaml` | `global.tenant_id` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AD_DOMAIN_NAME__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Network / 02 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__TEST_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_BUDGET_ALERT_EMAIL__` | `scopes/test/env.yaml` | `global.contacts.budget_alert_emails.0` | Network / 02 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_COST_CENTER__` | `scopes/test/env.yaml` | `global.tags.cost_center` | Network / 02 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TEST_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_HEAVY_DEV_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.definition_id` | Network / 02 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.versions.1.0.2.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_NVA_OFFER__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.offer` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__TEST_NVA_OFFER__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.product` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__TEST_NVA_OFFER__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.offer` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__TEST_NVA_OFFER__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.product` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__TEST_NVA_PUBLISHER__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__TEST_NVA_PUBLISHER__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__TEST_NVA_PUBLISHER__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__TEST_NVA_PUBLISHER__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__TEST_NVA_SKU__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.sku` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__TEST_NVA_SKU__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.name` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__TEST_NVA_SKU__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.sku` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__TEST_NVA_SKU__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.name` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__TEST_NVA_SSH_PUBLIC_KEY__` | `scopes/test/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.ssh_public_key` | Network / 02 | Only when enabled: true | OpenSSH public key, e.g. ssh-ed25519 <base64-key> |
| `__TEST_NVA_SSH_PUBLIC_KEY__` | `scopes/test/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.ssh_public_key` | Network / 02 | Only when enabled: true | OpenSSH public key, e.g. ssh-ed25519 <base64-key> |
| `__TEST_OFFICE_WORKER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.definition_id` | Network / 02 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.versions.1.0.2.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OPENAI_USERS_GROUP_ID__` | `scopes/test/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_OWNER_EMAIL__` | `scopes/test/env.yaml` | `global.tags.owner` | Network / 02 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_RUNNER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.definition_id` | Network / 02 | Only when enabled: true | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_SPOKE_1_NETWORK_RG__` | `scopes/test/network/network.yaml` | `network.external_runner_spokes.spokes.westeurope.spoke-1.resource_group_name` | Network / 02 | Always for Stage | Azure resource group name, e.g. rg-we-test-network |
| `__TEST_SPOKE_1_VNET_NAME__` | `scopes/test/network/network.yaml` | `network.external_runner_spokes.spokes.westeurope.spoke-1.name` | Network / 02 | Always for Stage | Azure VNet name, e.g. we-test-vnet-spoke-1 |
| `__TEST_STATE_CONTAINER_NAME__` | `scopes/test/env.yaml` | `global.state_backend.container_name` | Network / 02 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__TEST_STATE_RG_NAME__` | `scopes/test/env.yaml` | `global.state_backend.resource_group_name` | Network / 02 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__TEST_STATE_STORAGE_ACCOUNT__` | `scopes/test/env.yaml` | `global.state_backend.storage_account_name` | Network / 02 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__TEST_SUBSCRIPTION_ID__` | `scopes/test/env.yaml` | `global.subscription_id` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Network / 02 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |

### Stage 03 - Platform Ops

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/test/env.yaml` | `global.company_code` | Platform Ops / 03 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__TENANT_ID__` | `scopes/test/env.yaml` | `global.tenant_id` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AD_DOMAIN_NAME__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Platform Ops / 03 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__TEST_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_BUDGET_ALERT_EMAIL__` | `scopes/test/env.yaml` | `global.contacts.budget_alert_emails.0` | Platform Ops / 03 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_COST_CENTER__` | `scopes/test/env.yaml` | `global.tags.cost_center` | Platform Ops / 03 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TEST_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_HEAVY_DEV_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.definition_id` | Platform Ops / 03 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.versions.1.0.2.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OFFICE_WORKER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.definition_id` | Platform Ops / 03 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.versions.1.0.2.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OPENAI_USERS_GROUP_ID__` | `scopes/test/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_OWNER_EMAIL__` | `scopes/test/env.yaml` | `global.tags.owner` | Platform Ops / 03 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_RUNNER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.definition_id` | Platform Ops / 03 | Only when enabled: true | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_STATE_CONTAINER_NAME__` | `scopes/test/env.yaml` | `global.state_backend.container_name` | Platform Ops / 03 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__TEST_STATE_RG_NAME__` | `scopes/test/env.yaml` | `global.state_backend.resource_group_name` | Platform Ops / 03 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__TEST_STATE_STORAGE_ACCOUNT__` | `scopes/test/env.yaml` | `global.state_backend.storage_account_name` | Platform Ops / 03 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__TEST_SUBSCRIPTION_ID__` | `scopes/test/env.yaml` | `global.subscription_id` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Platform Ops / 03 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |

### Stage 04 - AVD

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/test/env.yaml` | `global.company_code` | AVD / 04 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__TENANT_ID__` | `scopes/test/env.yaml` | `global.tenant_id` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AD_DOMAIN_NAME__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | AVD / 04 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__TEST_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_AVD_FINANCE_NE_GROUP_ID__` | `scopes/test/avd/ne/hp-01/appgroups.yaml` | `avd.appgroups.northeurope.ag-finance.assigned_group_ids.0` | AVD / 04 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AVD_FINANCE_WE_GROUP_ID__` | `scopes/test/avd/we/hp-01/appgroups.yaml` | `avd.appgroups.westeurope.ag-finance.assigned_group_ids.0` | AVD / 04 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AZURE_FILES_PRIVATE_DNS_ZONE_ID__` | `scopes/test/avd/ne/hp-01/fslogix.yaml` | `avd.hostpools.northeurope.pool-finance.fslogix.private_dns_zone_id` | AVD / 04 | Only when enabled: true | Private DNS zone ARM ID ending in Microsoft.Network/privateDnsZones/privatelink.file.core.windows.net |
| `__TEST_AZURE_FILES_PRIVATE_DNS_ZONE_ID__` | `scopes/test/avd/we/hp-01/fslogix.yaml` | `avd.hostpools.westeurope.pool-finance.fslogix.private_dns_zone_id` | AVD / 04 | Only when enabled: true | Private DNS zone ARM ID ending in Microsoft.Network/privateDnsZones/privatelink.file.core.windows.net |
| `__TEST_BUDGET_ALERT_EMAIL__` | `scopes/test/env.yaml` | `global.contacts.budget_alert_emails.0` | AVD / 04 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_COST_CENTER__` | `scopes/test/env.yaml` | `global.tags.cost_center` | AVD / 04 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TEST_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.versions.1.0.0.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_HEAVY_DEV_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.definition_id` | AVD / 04 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.versions.1.0.2.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OFFICE_WORKER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.definition_id` | AVD / 04 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.versions.1.0.2.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OPENAI_USERS_GROUP_ID__` | `scopes/test/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_OWNER_EMAIL__` | `scopes/test/env.yaml` | `global.tags.owner` | AVD / 04 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_RUNNER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.definition_id` | AVD / 04 | Only when enabled: true | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_STATE_CONTAINER_NAME__` | `scopes/test/env.yaml` | `global.state_backend.container_name` | AVD / 04 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__TEST_STATE_RG_NAME__` | `scopes/test/env.yaml` | `global.state_backend.resource_group_name` | AVD / 04 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__TEST_STATE_STORAGE_ACCOUNT__` | `scopes/test/env.yaml` | `global.state_backend.storage_account_name` | AVD / 04 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__TEST_SUBSCRIPTION_ID__` | `scopes/test/env.yaml` | `global.subscription_id` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | AVD / 04 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |

### Stage 05 - Windows 365

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/test/env.yaml` | `global.company_code` | Windows 365 / 05 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__TENANT_ID__` | `scopes/test/env.yaml` | `global.tenant_id` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_AD_DOMAIN_NAME__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Windows 365 / 05 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__TEST_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_BUDGET_ALERT_EMAIL__` | `scopes/test/env.yaml` | `global.contacts.budget_alert_emails.0` | Windows 365 / 05 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_CENTRAL_LOG_ANALYTICS_WORKSPACE_ID__` | `scopes/test/w365/w365.yaml` | `w365.host_configuration.log_analytics_workspace_id` | Windows 365 / 05 | Only when enabled: true | Workspace ARM ID ending in Microsoft.OperationalInsights/workspaces/law-example |
| `__TEST_CLOUD_PC_IMAGE_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__TEST_CLOUD_PC_IMAGE_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__TEST_COST_CENTER__` | `scopes/test/env.yaml` | `global.tags.cost_center` | Windows 365 / 05 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__TEST_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_HEAVY_DEV_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.definition_id` | Windows 365 / 05 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.heavy-dev.versions.1.0.2.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OFFICE_WORKER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.definition_id` | Windows 365 / 05 | Always for Stage | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.office-worker.versions.1.0.2.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__TEST_OPENAI_USERS_GROUP_ID__` | `scopes/test/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_OWNER_EMAIL__` | `scopes/test/env.yaml` | `global.tags.owner` | Windows 365 / 05 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__TEST_PRIVILEGED_CLOUD_PC_IMAGE_ID__` | `scopes/test/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.northeurope.policy-privileged.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__TEST_PRIVILEGED_CLOUD_PC_IMAGE_ID__` | `scopes/test/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.westeurope.policy-privileged.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__TEST_RUNNER_IMAGE_DEFINITION_ID__` | `scopes/test/services/shared-images/definitions/win11-avd-26h2.yaml` | `compute_gallery.images.github-runner-ubuntu.definition_id` | Windows 365 / 05 | Only when enabled: true | Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example |
| `__TEST_STANDARD_AUTOPATCH_GROUP_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.autopatch_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_STANDARD_AUTOPATCH_GROUP_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.autopatch_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_STATE_CONTAINER_NAME__` | `scopes/test/env.yaml` | `global.state_backend.container_name` | Windows 365 / 05 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__TEST_STATE_RG_NAME__` | `scopes/test/env.yaml` | `global.state_backend.resource_group_name` | Windows 365 / 05 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__TEST_STATE_STORAGE_ACCOUNT__` | `scopes/test/env.yaml` | `global.state_backend.storage_account_name` | Windows 365 / 05 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__TEST_SUBSCRIPTION_ID__` | `scopes/test/env.yaml` | `global.subscription_id` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__TEST_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/test/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Windows 365 / 05 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__TEST_W365_PRIVILEGED_LICENSE_GROUP_ID__` | `scopes/test/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.northeurope.policy-privileged.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_W365_PRIVILEGED_LICENSE_GROUP_ID__` | `scopes/test/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.westeurope.policy-privileged.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_W365_STANDARD_LICENSE_GROUP_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TEST_W365_STANDARD_LICENSE_GROUP_ID__` | `scopes/test/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

## Prod

### Stage 02 - Network

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/prod/env.yaml` | `global.company_code` | Network / 02 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Network / 02 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.domain_name` | Network / 02 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.safe_mode_admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_BUDGET_ALERT_EMAIL__` | `scopes/prod/env.yaml` | `global.contacts.budget_alert_emails.0` | Network / 02 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_CENTRAL_DNS_RESOURCE_GROUP__` | `scopes/prod/network/network.yaml` | `network.central_private_dns.resource_group_name` | Network / 02 | Only when enabled: true | Azure resource group name, e.g. rg-we-test-network |
| `__PROD_COST_CENTER__` | `scopes/prod/env.yaml` | `global.tags.cost_center` | Network / 02 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__PROD_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/github-runner-ubuntu.yaml` | `image_definitions.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.heavy-dev.versions.1.0.2.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_NVA_OFFER__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.offer` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__PROD_NVA_OFFER__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.product` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__PROD_NVA_OFFER__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.offer` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__PROD_NVA_OFFER__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.product` | Network / 02 | Only when enabled: true | Marketplace offer, e.g. fortinet_fortigate-vm_v5 |
| `__PROD_NVA_PUBLISHER__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__PROD_NVA_PUBLISHER__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__PROD_NVA_PUBLISHER__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__PROD_NVA_PUBLISHER__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.publisher` | Network / 02 | Only when enabled: true | Marketplace publisher, e.g. fortinet |
| `__PROD_NVA_SKU__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_image.sku` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__PROD_NVA_SKU__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.marketplace_plan.name` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__PROD_NVA_SKU__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_image.sku` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__PROD_NVA_SKU__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.marketplace_plan.name` | Network / 02 | Only when enabled: true | Marketplace SKU, e.g. fortinet_fg-vm |
| `__PROD_NVA_SSH_PUBLIC_KEY__` | `scopes/prod/network/hubs/ne/hub-01/edge.yaml` | `network.hubs.northeurope.hub-1.nva.ssh_public_key` | Network / 02 | Only when enabled: true | OpenSSH public key, e.g. ssh-ed25519 <base64-key> |
| `__PROD_NVA_SSH_PUBLIC_KEY__` | `scopes/prod/network/hubs/we/hub-01/edge.yaml` | `network.hubs.westeurope.hub-1.nva.ssh_public_key` | Network / 02 | Only when enabled: true | OpenSSH public key, e.g. ssh-ed25519 <base64-key> |
| `__PROD_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.office-worker.versions.1.0.2.managed_image_id` | Network / 02 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OPENAI_USERS_GROUP_ID__` | `scopes/prod/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_OWNER_EMAIL__` | `scopes/prod/env.yaml` | `global.tags.owner` | Network / 02 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_STATE_CONTAINER_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.container_name` | Network / 02 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__PROD_STATE_RG_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.resource_group_name` | Network / 02 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__PROD_STATE_STORAGE_ACCOUNT__` | `scopes/prod/env.yaml` | `global.state_backend.storage_account_name` | Network / 02 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__PROD_SUBSCRIPTION_ID__` | `scopes/prod/env.yaml` | `global.subscription_id` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_secret_uri` | Network / 02 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Network / 02 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_vault_id` | Network / 02 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__TENANT_ID__` | `scopes/prod/env.yaml` | `global.tenant_id` | Network / 02 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 03 - Platform Ops

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/prod/env.yaml` | `global.company_code` | Platform Ops / 03 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Platform Ops / 03 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.domain_name` | Platform Ops / 03 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.safe_mode_admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_BUDGET_ALERT_EMAIL__` | `scopes/prod/env.yaml` | `global.contacts.budget_alert_emails.0` | Platform Ops / 03 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_COST_CENTER__` | `scopes/prod/env.yaml` | `global.tags.cost_center` | Platform Ops / 03 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__PROD_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/github-runner-ubuntu.yaml` | `image_definitions.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.heavy-dev.versions.1.0.2.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.office-worker.versions.1.0.2.managed_image_id` | Platform Ops / 03 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OPENAI_USERS_GROUP_ID__` | `scopes/prod/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_OWNER_EMAIL__` | `scopes/prod/env.yaml` | `global.tags.owner` | Platform Ops / 03 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_STATE_CONTAINER_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.container_name` | Platform Ops / 03 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__PROD_STATE_RG_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.resource_group_name` | Platform Ops / 03 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__PROD_STATE_STORAGE_ACCOUNT__` | `scopes/prod/env.yaml` | `global.state_backend.storage_account_name` | Platform Ops / 03 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__PROD_SUBSCRIPTION_ID__` | `scopes/prod/env.yaml` | `global.subscription_id` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_secret_uri` | Platform Ops / 03 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Platform Ops / 03 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_vault_id` | Platform Ops / 03 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__TENANT_ID__` | `scopes/prod/env.yaml` | `global.tenant_id` | Platform Ops / 03 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 04 - AVD

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/prod/env.yaml` | `global.company_code` | AVD / 04 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | AVD / 04 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.domain_name` | AVD / 04 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.safe_mode_admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_AVD_FINANCE_NE_GROUP_ID__` | `scopes/prod/avd/ne/hp-01/appgroups.yaml` | `avd.appgroups.northeurope.ag-finance.assigned_group_ids.0` | AVD / 04 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_AVD_FINANCE_WE_GROUP_ID__` | `scopes/prod/avd/we/hp-01/appgroups.yaml` | `avd.appgroups.westeurope.ag-finance.assigned_group_ids.0` | AVD / 04 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_BUDGET_ALERT_EMAIL__` | `scopes/prod/env.yaml` | `global.contacts.budget_alert_emails.0` | AVD / 04 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_COST_CENTER__` | `scopes/prod/env.yaml` | `global.tags.cost_center` | AVD / 04 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__PROD_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/github-runner-ubuntu.yaml` | `image_definitions.github-runner-ubuntu.versions.1.0.0.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.heavy-dev.versions.1.0.2.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.office-worker.versions.1.0.2.managed_image_id` | AVD / 04 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OPENAI_USERS_GROUP_ID__` | `scopes/prod/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_OWNER_EMAIL__` | `scopes/prod/env.yaml` | `global.tags.owner` | AVD / 04 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_STATE_CONTAINER_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.container_name` | AVD / 04 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__PROD_STATE_RG_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.resource_group_name` | AVD / 04 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__PROD_STATE_STORAGE_ACCOUNT__` | `scopes/prod/env.yaml` | `global.state_backend.storage_account_name` | AVD / 04 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__PROD_SUBSCRIPTION_ID__` | `scopes/prod/env.yaml` | `global.subscription_id` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_secret_uri` | AVD / 04 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | AVD / 04 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_vault_id` | AVD / 04 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__TENANT_ID__` | `scopes/prod/env.yaml` | `global.tenant_id` | AVD / 04 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |

### Stage 05 - Windows 365

| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |
| --- | --- | --- | --- | --- | --- |
| `__COMPANY_CODE__` | `scopes/prod/env.yaml` | `global.company_code` | Windows 365 / 05 | Always for Stage | Short lowercase alphanumeric prefix, e.g. contoso |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.domain_name` | Windows 365 / 05 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DOMAIN_NAME__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.domain_name` | Windows 365 / 05 | Only when enabled: true | AD DNS name, e.g. corp.example.org |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.ad_ds_config.safe_mode_admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_AD_DSRM_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.ad_ds_config.safe_mode_admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_BUDGET_ALERT_EMAIL__` | `scopes/prod/env.yaml` | `global.contacts.budget_alert_emails.0` | Windows 365 / 05 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_CENTRAL_LOG_ANALYTICS_WORKSPACE_ID__` | `scopes/prod/w365/w365.yaml` | `w365.host_configuration.log_analytics_workspace_id` | Windows 365 / 05 | Only when enabled: true | Workspace ARM ID ending in Microsoft.OperationalInsights/workspaces/law-example |
| `__PROD_CLOUD_PC_IMAGE_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__PROD_CLOUD_PC_IMAGE_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__PROD_COST_CENTER__` | `scopes/prod/env.yaml` | `global.tags.cost_center` | Windows 365 / 05 | Always for Stage | Finance tag, e.g. CC-1042 |
| `__PROD_GITHUB_RUNNER_UBUNTU_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/github-runner-ubuntu.yaml` | `image_definitions.github-runner-ubuntu.versions.1.0.0.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_HEAVY_DEV_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.heavy-dev.versions.1.0.2.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OFFICE_WORKER_MANAGED_IMAGE_ID__` | `scopes/prod/services/shared-images/definitions/win11-avd.yaml` | `image_definitions.office-worker.versions.1.0.2.managed_image_id` | Windows 365 / 05 | Only when enabled: true | Compute image ARM ID ending in Microsoft.Compute/images/image-example |
| `__PROD_OPENAI_USERS_GROUP_ID__` | `scopes/prod/services/ai-services/we/openai-01/openai.yaml` | `platform_ops.ai.rbac_assignments.principal_ids.0` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_OWNER_EMAIL__` | `scopes/prod/env.yaml` | `global.tags.owner` | Windows 365 / 05 | Always for Stage | Mailbox address, e.g. ops@example.org |
| `__PROD_PRIVILEGED_CLOUD_PC_IMAGE_ID__` | `scopes/prod/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.northeurope.policy-privileged.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__PROD_PRIVILEGED_CLOUD_PC_IMAGE_ID__` | `scopes/prod/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.westeurope.policy-privileged.image_id` | Windows 365 / 05 | Only when enabled: true | Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages |
| `__PROD_STANDARD_AUTOPATCH_GROUP_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.autopatch_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_STANDARD_AUTOPATCH_GROUP_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.autopatch_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_STATE_CONTAINER_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.container_name` | Windows 365 / 05 | Always for Stage | Lowercase blob container name, e.g. tfstate |
| `__PROD_STATE_RG_NAME__` | `scopes/prod/env.yaml` | `global.state_backend.resource_group_name` | Windows 365 / 05 | Always for Stage | Azure resource group name, e.g. rg-test-tfstate |
| `__PROD_STATE_STORAGE_ACCOUNT__` | `scopes/prod/env.yaml` | `global.state_backend.storage_account_name` | Windows 365 / 05 | Always for Stage | 3-24 lowercase letters or digits, e.g. sttesttfstate01 |
| `__PROD_SUBSCRIPTION_ID__` | `scopes/prod/env.yaml` | `global.subscription_id` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_SECRET_URI__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_secret_uri` | Windows 365 / 05 | Only when enabled: true | Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version> |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-01/vm.yaml` | `compute_vms.domain_controllers.dc-01.admin_password_vault_id` | Windows 365 / 05 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__PROD_VM_ADMIN_PASSWORD_VAULT_ID__` | `scopes/prod/services/compute-vms/domain-controllers/we/dc-02/vm.yaml` | `compute_vms.domain_controllers.dc-02.admin_password_vault_id` | Windows 365 / 05 | Only when enabled: true | Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example |
| `__PROD_W365_PRIVILEGED_LICENSE_GROUP_ID__` | `scopes/prod/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.northeurope.policy-privileged.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_W365_PRIVILEGED_LICENSE_GROUP_ID__` | `scopes/prod/w365/policies/policy-privileged-01.yaml` | `w365.provisioning_policies.westeurope.policy-privileged.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_W365_STANDARD_LICENSE_GROUP_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.northeurope.policy-standard.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__PROD_W365_STANDARD_LICENSE_GROUP_ID__` | `scopes/prod/w365/policies/policy-standard-01.yaml` | `w365.provisioning_policies.westeurope.policy-standard.license_group_id` | Windows 365 / 05 | Only when enabled: true | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
| `__TENANT_ID__` | `scopes/prod/env.yaml` | `global.tenant_id` | Windows 365 / 05 | Always for Stage | UUID, e.g. 12345678-1234-1234-1234-123456789abc |
