# core-image-gallery

Provisions an Azure Compute Gallery (Shared Image Gallery) and dynamically
creates one `azurerm_shared_image` definition per entry in a YAML-sourced
map (e.g. `office-worker`, `heavy-dev`). Consumers such as
[`mw-avd`](/modules/mw-avd/README.md) resolve a published version of one of
these definitions (via `azurerm_shared_image_version`) to build session
hosts from a golden image instead of a marketplace image.

This module only manages the gallery and its image *definitions*.
Publishing image *versions* (the actual VHD/managed-image snapshots) is
left to a separate image-build pipeline, since that lifecycle (build,
test, replicate, deprecate) is independent of Terraform's apply cycle.

## Why a module (and not inline resources)

Keeps the gallery + image definitions reusable across any workload stack
that needs golden images (AVD today, potentially others later), following
the standard module shape described in
[docs/module-implementation-guide.md](/docs/module-implementation-guide.md).

## YAML schema

Configured under `global.compute_gallery` in `environments/<environment>.yaml`,
since the gallery is a shared platform resource, not specific to any one
stack:

```yaml
global:
  compute_gallery:
    enabled: true
    name: "gal__COMPANY_CODE__weu001"
    description: "Shared Compute Gallery for golden images."
    images:
      office-worker:
        os_type: "Windows"
        hyperv_generation: "V2"
        specialized: false
        trusted_launch_enabled: true
        description: "Standard office worker desktop image."
        identifier:
          publisher: "__COMPANY_CODE__"
          offer: "avd-images"
          sku: "office-worker"
      heavy-dev:
        os_type: "Windows"
        hyperv_generation: "V2"
        specialized: false
        trusted_launch_enabled: true
        description: "Heavy developer workstation image."
        identifier:
          publisher: "__COMPANY_CODE__"
          offer: "avd-images"
          sku: "heavy-dev"
```

- `enabled` — Main switch; the consuming stack skips provisioning the
  gallery (and gates any gallery-sourced host pools to marketplace images)
  when `false`.
- `images` — a map keyed by a stable short name referenced elsewhere (e.g.
  `stacks.avd.host_pools.<pool>.image_source.gallery_image_key`); every
  key becomes one `azurerm_shared_image` definition.

## Inputs / Outputs

See [variables.tf](./variables.tf) and [outputs.tf](./outputs.tf).

## Consumers

- `stacks/04-lz-modern-workplace-infra` — provisions the gallery (when
  `global.compute_gallery.enabled`) and resolves `image_definition_ids`
  into `azurerm_shared_image_version` data sources consumed by
  `modules/mw-avd` session hosts.
