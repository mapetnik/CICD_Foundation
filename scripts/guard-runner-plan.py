#!/usr/bin/env python3
"""Reject runner deletes in the ordinary domain execution path."""

import json
import argparse
import re
import sys


ROOT_RUNNER_TYPES = {
    "azurerm_resource_group", "azurerm_management_lock",
    "azurerm_application_insights_workbook", "azurerm_monitor_scheduled_query_rules_alert_v2",
}
RUNNER_TYPES = ROOT_RUNNER_TYPES | {
    "azurerm_linux_virtual_machine_scale_set", "azurerm_network_security_group",
    "azurerm_service_plan", "azurerm_storage_account", "azurerm_private_endpoint",
    "azurerm_storage_container", "azurerm_storage_table", "azurerm_storage_queue",
    "azurerm_resource_group_template_deployment",
    "azurerm_function_app_flex_consumption", "azurerm_monitor_diagnostic_setting",
}


def runner_address(address):
    return (
        address.startswith(("module.github_vmss_runners[", "module.github_vmss_runners."))
        or any(address.startswith(f"{kind}.github_runners[") for kind in ROOT_RUNNER_TYPES)
    )


def protected_deletes(plan):
    for resource in plan["resource_changes"] if "resource_changes" in plan else ():
        address = resource["address"]
        if runner_address(address) and "delete" in resource["change"]["actions"]:
            yield address


def protected_creates(plan):
    for resource in plan.get("resource_changes", ()):
        if runner_address(resource["address"]) and "create" in resource["change"]["actions"]:
            yield resource["address"]


def dedicated_destroy(plan, group_id):
    group = group_id.lower()
    if not re.fullmatch(r"/subscriptions/[0-9a-f-]+/resourcegroups/[a-z0-9_.()-]+-github-runners", group):
        raise ValueError("Expected the dedicated runner resource group ID")
    if plan.get("errored") or plan.get("complete") is False or plan.get("resource_drift"):
        raise ValueError("Terraform plan is incomplete")
    identifiers = set()
    types = set()
    for resource in plan["resource_changes"]:
        change = resource["change"]
        actions = change["actions"]
        if resource.get("previous_address") or resource.get("deposed") or change.get("importing"):
            raise ValueError("Moves, imports and deposed resources are prohibited")
        if actions == ["no-op"] or (resource["mode"] == "data" and actions == ["read"]):
            continue
        address = resource["address"]
        if (actions != ["delete"] or resource["mode"] != "managed"
            or resource["type"] not in RUNNER_TYPES or not runner_address(address)):
            raise ValueError(f"Unexpected {actions} for {address}")
        before = change["before"]
        resource_id = (before.get("resource_manager_id") or before["id"]).lower()
        if not (resource_id == group or resource_id.startswith(group + "/providers/")):
            raise ValueError(f"Resource outside the dedicated group: {address}")
        if "/providers/microsoft.network/privatednszones/" in resource_id or "/providers/microsoft.keyvault/" in resource_id:
            raise ValueError(f"Shared infrastructure is prohibited: {address}")
        types.add(resource["type"])
        identifiers.add(resource_id)
    if not {"azurerm_resource_group", "azurerm_management_lock", "azurerm_linux_virtual_machine_scale_set"} <= types:
        raise ValueError("Plan must contain the dedicated group, lock and VMSS deletes")
    for key, change in plan.get("output_changes", {}).items():
        if change["actions"] != ["no-op"] and key not in {
            "github_runner_function_principal_ids", "github_runner_deployment_targets", "github_runner_control_pools",
        }:
            raise ValueError(f"Unrelated Terraform output change: {key}")
    return identifiers


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destroy-group-id")
    args = parser.parse_args()
    try:
        plan = json.load(sys.stdin)
        if not isinstance(plan, dict) or not str(plan.get("format_version", "")).startswith("1."):
            raise ValueError("unrecognized Terraform plan format")
        if args.destroy_group_id:
            print(json.dumps(sorted(dedicated_destroy(plan, args.destroy_group_id))))
            sys.exit()
        blocked = list(protected_deletes(plan))
        creates = list(protected_creates(plan))
    except (KeyError, TypeError, ValueError) as exc:
        sys.exit(f"Runner protection rejected the saved Terraform plan: {exc}")
    if blocked:
        sys.exit("Runner delete or replace requires the separate drain and destroy path: " + ", ".join(blocked))
    if creates:
        sys.exit("Runner creation requires the approved initialize path: " + ", ".join(creates))
