"""Validate restricted Terraform plans for pending workload resource groups."""
import json
import re


ADDRESS = re.compile(r'^azurerm_resource_group\.(network|avd|storage)\["[a-z0-9]+"\]$|^azurerm_resource_group\.(platform|gallery|github_runners)\[0\]$')


def validate(plan, expected):
    """Reject every plan mutation except the exact named group creations."""
    if not isinstance(plan, dict) or not isinstance(expected, dict) or not expected:
        raise ValueError("Expected a non-empty resource group plan")
    if any(not isinstance(a, str) or not ADDRESS.fullmatch(a) or not isinstance(n, str) or not n
           for a, n in expected.items()):
        raise ValueError("Invalid resource group address or name")
    if plan.get("resource_drift") or plan.get("output_changes"):
        raise ValueError("Drift or output changes are not permitted")
    changes = plan.get("resource_changes")
    if not isinstance(changes, list):
        raise ValueError("Missing Terraform resource changes")
    found = set()
    for item in changes:
        if not isinstance(item, dict) or not isinstance(item.get("change"), dict):
            raise ValueError("Malformed Terraform resource change")
        change = item["change"]
        actions = change.get("actions")
        if actions == ["no-op"]:
            continue
        address = item.get("address")
        if (address not in expected or address in found or item.get("mode") != "managed"
                or item.get("type") != "azurerm_resource_group" or actions != ["create"]
                or change.get("before") is not None or change.get("importing")
                or not isinstance(change.get("after"), dict)
                or change["after"].get("name") != expected[address]):
            raise ValueError("Plan contains an unexpected mutation")
        found.add(address)
    if found != set(expected):
        raise ValueError("Plan does not create every expected group")
    return True


def validate_json(raw, expected):
    return validate(json.loads(raw), expected)
