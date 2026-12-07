"""Resolve Terraform-owned workload resource groups from resolved scope data."""

import json
import re
import sys
from deployment_contract import binding


def resolve(scope, config, tenant):
    binding(scope, "network")
    settings = config["global"]
    if settings["environment"] != scope:
        raise ValueError("Configuration scope does not match")
    naming = tenant["tenant"]["naming_standards"]
    prefixes = {key: re.sub(r"[^a-z0-9]", "", value.lower())
                for key, value in naming["prefixes"].items()}
    company = re.sub(r"[^a-z0-9]", "", settings["company_code"].lower())
    codes = naming["region_short_codes"]
    subscription = settings["subscription_id"]
    backend = settings["state_backend"]["resource_group_name"]
    if not company or not subscription or "__" in subscription or "__" in backend:
        raise ValueError("Unresolved workload or backend identifiers")
    groups = {}

    def add(name, location, component, address):
        if not isinstance(name, str) or not name or "__" in name or not location:
            raise ValueError("Unresolved resource group name or location")
        if name.lower() == backend.lower():
            raise ValueError("Workload resource group overlaps the state backend")
        key = name.lower()
        if key in groups and groups[key]["location"].lower() != location.lower():
            raise ValueError("Resource group has conflicting locations")
        if key in groups and (groups[key]["terraform_root"] != component or groups[key]["terraform_address"] != address):
            raise ValueError("Resource group has ambiguous Terraform ownership")
        storage_scope, state_key = binding(scope, component)
        groups.setdefault(key, {"name": name, "location": location, "components": [],
                               "terraform_root": component, "terraform_address": address,
                               "backend_binding": {"storage_scope": storage_scope, "key": state_key}})
        if component not in groups[key]["components"]:
            groups[key]["components"].append(component)

    def regional(region, component, label):
        code = codes.get(region)
        if not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9]{1,5}", code):
            raise ValueError(f"Invalid region code for {region}")
        resource = {"network": "network", "avd": "avd", "w365": "storage"}[component]
        add(f"{prefixes['resource_group']}-{company}-{label}-{scope}-{code}-001", region, component,
            f'azurerm_resource_group.{resource}[{json.dumps(region)}]')

    network = config.get("network", {})
    network_regions = set()
    for kind in ("hubs", "spokes"):
        for region, entries in (network.get(kind) or {}).items():
            if any(isinstance(item, dict) and item.get("enabled") is True for item in (entries or {}).values()):
                network_regions.add(region)
    for region, groups_by_name in (network.get("security_groups") or {}).items():
        if any(isinstance(item, dict) and item.get("enabled") is True for item in (groups_by_name or {}).values()):
            network_regions.add(region)
    for region in network_regions:
        regional(region, "network", "network")

    avd = config.get("avd", {})
    for kind in ("hostpools", "appgroups", "workspaces"):
        for region, entries in (avd.get(kind) or {}).items():
            if any(isinstance(item, dict) and item.get("enabled") is True for item in (entries or {}).values()):
                regional(region, "avd", prefixes["avd"])

    w365 = config.get("w365", {})
    policies = w365.get("provisioning_policies", w365)
    for region, entries in (policies or {}).items():
        if not isinstance(entries, dict):
            continue
        if any(isinstance(item, dict) and item.get("enabled") is True
               and isinstance(item.get("storage"), dict) and item["storage"].get("enabled") is True
               for item in entries.values()):
            regional(region, "w365", prefixes["w365"])

    platform = config.get("platform_ops", {})
    location = settings["location"]
    code = codes.get(location)
    if not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9]{1,5}", code):
        raise ValueError("Invalid platform region code")
    suffix = f"{company}-{scope}-{code}"
    raw_prefix = naming["prefixes"]["resource_group"]
    if platform.get("enabled") is True and (platform.get("logging") or {}).get("enabled") is True:
        add(f"{raw_prefix}-{suffix}-platform-ops", location, "platform", "azurerm_resource_group.platform[0]")
    if platform.get("enabled") is True and any((platform.get(k) or {}).get("enabled") is True for k in ("logging", "ai")):
        add(f"{raw_prefix}-{suffix}-services", location, "services", "azurerm_resource_group.platform[0]")
    runners = platform.get("github_vmss_runners") or {}
    # Older scope fragments use ``github_vmss_runners: {enabled: true}``.
    # Treat that as the original single runner while ignoring scalar metadata
    # when processing the current per-runner map format.
    if isinstance(runners, dict) and runners.get("enabled") is True:
        runner_entries = {"we/runner-01": {"enabled": True}}
    elif isinstance(runners, dict):
        runner_entries = {key: runner for key, runner in runners.items() if isinstance(runner, dict)}
    else:
        runner_entries = {}
    for key, runner in runner_entries.items():
        if runner.get("enabled") is True:
            runner_suffix = suffix if key == "we/runner-01" else f"{company}-{scope}-{key.replace('/', '-')}"
            runner_subnet = runner.get("network", {}).get("runner_subnet_ref", "").split(".")
            runner_location = runner_subnet[1] if len(runner_subnet) == 4 else location
            add(f"{raw_prefix}-{runner_suffix}-github-runners", runner_location, "services", f'azurerm_resource_group.github_runners["{key}"]')
    gallery = config.get("compute_gallery") or {}
    if gallery.get("enabled") is True and gallery.get("name"):
        add(gallery["resource_group"], gallery["location"], "platform", "azurerm_resource_group.gallery[0]")

    result = []
    for group in sorted(groups.values(), key=lambda item: item["name"].lower()):
        group["components"].sort()
        group["scope"] = f"/subscriptions/{subscription}/resourceGroups/{group['name']}"
        result.append(group)
    return result


def pending_plan_mappings(scope, inventory, pending, backend):
    """Map RBAC's pending scope IDs to root-specific plan validator inputs."""
    binding(scope, "network")
    if not isinstance(inventory, list) or not isinstance(pending, list):
        raise ValueError("Invalid pending workload inventory")
    by_scope, owners = {}, set()
    for item in inventory:
        group_scope = item["scope"]
        if not isinstance(group_scope, str) or group_scope.lower() in by_scope or item["name"].lower() == backend.lower():
            raise ValueError("Ambiguous or backend workload scope")
        root, address, region = item["terraform_root"], item["terraform_address"], item["location"]
        expected_addresses = {
            "network": {f'azurerm_resource_group.network[{json.dumps(region)}]'},
            "avd": {f'azurerm_resource_group.avd[{json.dumps(region)}]'},
            "w365": {f'azurerm_resource_group.storage[{json.dumps(region)}]'},
            "platform": {"azurerm_resource_group.platform[0]", "azurerm_resource_group.gallery[0]"},
            "services": {"azurerm_resource_group.platform[0]"},
        }
        storage_scope, key = binding(scope, root)
        known_address = address in expected_addresses.get(root, set()) or (
            root == "services" and re.fullmatch(r'azurerm_resource_group[.]github_runners\["[a-z0-9-]+/[a-z0-9-]+"\]', address)
        )
        if not known_address or item["backend_binding"] != {"storage_scope": storage_scope, "key": key}:
            raise ValueError("Unknown address or incorrect State binding")
        if (root, address) in owners:
            raise ValueError("Ambiguous Terraform address")
        owners.add((root, address))
        by_scope[group_scope.lower()] = item
    result, seen = {}, set()
    for value in pending:
        if not isinstance(value, str) or value.lower() in seen or value.lower() not in by_scope:
            raise ValueError("Unknown or duplicate pending scope")
        seen.add(value.lower())
        item = by_scope[value.lower()]
        root = item["terraform_root"]
        entry = result.setdefault(root, {"backend_binding": item["backend_binding"], "expected": {}})
        if item["terraform_address"] in entry["expected"]:
            raise ValueError("Ambiguous Terraform address")
        entry["expected"][item["terraform_address"]] = item["name"]
    return result


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        print(json.dumps(resolve(data["scope"], data["config"], data["tenant"]), separators=(",", ":")))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Workload scope resolution failed: {exc}", file=sys.stderr)
        sys.exit(1)
