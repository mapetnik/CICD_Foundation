# modules/endpoint/ep-intune-policies
#
# Pushes JSON-defined Intune configuration (compliance policy, update
# ring, security baseline, and the Windows 365 provisioning policy) to
# Microsoft Graph via `az rest`, following the same pattern as the Windows
# 365 Azure Network Connection in modules/w365/mw-w365: write the
# payload to disk via the local provider (avoids shell quoting issues),
# then POST it with a triggers-hash-gated null_resource.
#
# NOTE: these are creates, not idempotent upserts - re-running `apply`
# after a manual change in the Intune portal, or after changing a
# template's content, will create a *new* object rather than updating the
# existing one, since the Graph API's deviceManagement/* collections are
# not modeled as full Terraform resources here. Review the `terraform
# plan` output and the Intune portal carefully before applying changes to
# an existing template.
locals {
  intune_templates = {
    compliance-w11 = {
      file     = "${path.module}/templates/compliance-w11.json"
      endpoint = "https://graph.microsoft.com/${var.graph_api_version}/deviceManagement/deviceCompliancePolicies"
    }
    update-ring-w365 = {
      # Rendered from templates/update-ring-w365.json.tpl via
      # local_file.update_ring_w365_payload below, injecting the caller's
      # feature_updates_deferral_days - NOT the raw .tpl file.
      file     = local_file.update_ring_w365_payload.filename
      endpoint = "https://graph.microsoft.com/${var.graph_api_version}/deviceManagement/deviceConfigurations"
    }
    security-baseline = {
      file     = "${path.module}/templates/security-baseline.json"
      endpoint = "https://graph.microsoft.com/${var.graph_api_version}/deviceManagement/groupPolicyConfigurations"
    }
    w365-provisioning = {
      file     = "${path.module}/templates/w365-provisioning.json"
      endpoint = "https://graph.microsoft.com/${var.graph_api_version}/deviceManagement/virtualEndpoint/provisioningPolicies"
    }
  }
}

# Renders templates/update-ring-w365.json.tpl with the caller's
# deferral-days setting and writes the result to disk (gitignored
# .generated/ dir under the calling stack's own module.path).
resource "local_file" "update_ring_w365_payload" {
  filename = "${path.module}/.generated/update-ring-w365.json"
  content = templatefile("${path.module}/templates/update-ring-w365.json.tpl", {
    feature_updates_deferral_days = var.feature_updates_deferral_days
  })

  file_permission = "0600"
}

resource "null_resource" "intune_config" {
  for_each = var.enabled_templates

  triggers = {
    content_hash = each.key == "update-ring-w365" ? sha256(local_file.update_ring_w365_payload.content) : filesha256(local.intune_templates[each.key].file)
    endpoint     = local.intune_templates[each.key].endpoint
  }

  provisioner "local-exec" {
    command = <<-EOT
      az rest --method POST \
        --url "${local.intune_templates[each.key].endpoint}" \
        --body @${local.intune_templates[each.key].file} \
        --headers "Content-Type=application/json"
    EOT
  }

  depends_on = [local_file.update_ring_w365_payload]
}
