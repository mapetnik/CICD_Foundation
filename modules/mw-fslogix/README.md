# mw-fslogix

Creates a dedicated Azure Files SMB share for AVD FSLogix profiles, with
YAML-driven Azure Files identity authentication, share-level group access,
and optional Azure Files backup.

The identity type is selected in the environment YAML and maps to the
AzureRM values `AADKERB`, `AD`, and `AADDS`. `AADKERBEROS` is the YAML
spelling for AzureRM's `AADKERB` value. AD DS requires its domain
properties in the YAML. Entra Kerberos does not use the
`active_directory` block, and Entra Domain Services lets Azure manage that
block.

When backup is enabled, the module creates a Recovery Services vault,
registers the storage account, creates a file-share policy, and protects
the share. The policy's `model` selects either `snapshot` or
`vault-standard`; frequency and retention settings are passed from YAML.
The YAML examples leave storage and backup disabled and identity/model
unselected until environment-specific prerequisites are supplied.

## Important prerequisites

- The selected Azure Files identity method must already be configured for
  the tenant and AVD session hosts. Entra Kerberos has additional Entra ID
  and session-host requirements.
- SMB share-level RBAC does not set the NTFS ACLs required for FSLogix
  profile containers. Configure the profile-root permissions separately.
- For restricted storage firewall access, the AVD subnet must have the
  `Microsoft.Storage` service endpoint enabled, and the route/NSG/firewall
  path must allow SMB over TCP 445.
- This module provisions storage and access only. Configure the FSLogix
  profile-container policy (including the share UNC path) on session hosts
  through the organization's chosen GPO, Intune, or image pipeline.
- Azure Backup places a resource lock on a registered storage account.
  Disable protection and unregister it before deleting the account.
- The deployment identity needs permission to create the configured Azure
  role assignments and manage Recovery Services protection.

## Environment YAML schema

The checked-in environments disable this module and leave identity and
backup choices unset. To enable it, fill the values from the environment
YAML. For Entra Kerberos, set `identity.type` to `AADKERBEROS`; for AD DS,
set it to `ActiveDirectory` and supply `active_directory`; for Entra Domain
Services, set it to `AADDS` and leave `active_directory` null. Either
`snapshot` or `vault-standard` can be selected as the backup model.

```yaml
stacks:
  avd:
    storage:
      enabled: false
      account_tier: "Premium"
      account_kind: "FileStorage"
      account_replication_type: "LRS"
      share_name: "fslogix-profiles"
      share_quota_gb: 5120
      network_access_restricted: true
      public_network_access_enabled: true
      network_rules_bypass: ["AzureServices"]
      identity:
        type: null # AADKERBEROS, ActiveDirectory, or AADDS
        default_share_level_permission: null
        active_directory: null
      share_access_groups:
        - key: "profile-users"
          object_id: "__FSLOGIX_USER_GROUP_OBJECT_ID__"
          role_definition_name: "Storage File Data SMB Share Contributor"
      backup:
        enabled: false
        model: null # snapshot or vault-standard
        vault:
          storage_mode_type: "LocallyRedundant"
          public_network_access_enabled: true
          cross_region_restore_enabled: false
        policy:
          frequency: "Daily"
          time: "23:00"
          timezone: "UTC"
          snapshot_retention_in_days: 14
          retention_daily:
            count: 30
          retention_weekly: null
          retention_monthly: null
          retention_yearly: null
    host_pools:
      pooled:
        application_group_access:
          - key: "desktop-users"
            group_object_id: "__AVD_USER_GROUP_OBJECT_ID__"
            role_definition_name: "Desktop Virtualization User"
```

For `ActiveDirectory`, the `active_directory` object contains
`domain_name`, `domain_guid`, `domain_sid`, `storage_sid`, `forest_name`,
and `netbios_domain_name`. For hourly backup, choose `frequency: "Hourly"`
and supply `policy.hourly` with `interval`, `start_time`, and
`window_duration`; daily backup requires `policy.time`.

## Inputs and outputs

See [variables.tf](./variables.tf) for the full input schema and
[outputs.tf](./outputs.tf) for the account, share, and vault outputs.
