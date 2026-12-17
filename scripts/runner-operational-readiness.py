"""Read-only readiness checks for runner operational dependencies."""

from datetime import datetime, timedelta, timezone
import json
import re
import subprocess
import sys

from scope_values import ROOT, load_scope_domains


def check_image_age(published, limit, now):
    if not isinstance(published, str):
        raise ValueError("Pinned runner image lacks its publication timestamp")
    timestamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
    if timestamp.tzinfo is None or not now - timedelta(days=limit) <= timestamp <= now:
        raise ValueError("Pinned runner image is stale or has an invalid publication time")


def azure_get(resource_id, version):
    if not re.fullmatch(r"/subscriptions/[0-9a-f-]+/resourceGroups/[\w.()-]+/providers/[\w./()-]+", resource_id, re.I):
        raise ValueError("Expected an ARM resource ID")
    return json.loads(subprocess.check_output([
        "az", "rest", "--method", "get", "--url",
        f"https://management.azure.com{resource_id}?api-version={version}", "--output", "json",
    ], text=True))


def check_firewall_rules(profile, prefixes):
    policy = profile["firewall_policy_id"]
    group = profile["rule_collection_group"]
    if not re.fullmatch(r"[\w.-]+", group):
        raise ValueError("Invalid firewall rule collection group")
    rules = azure_get(f"{policy}/ruleCollectionGroups/{group}", "2025-03-01")
    required = set().union(*map(set, profile["https"].values()))
    for prefix in prefixes:
        allowed = {
            fqdn.lower()
            for collection in rules["properties"]["ruleCollections"]
            if collection.get("action", {}).get("type") == "Allow"
            for rule in collection["rules"]
            if rule["ruleType"] == "ApplicationRule" and prefix in rule.get("sourceAddresses", [])
            and {"protocolType": "Https", "port": 443} in rule.get("protocols", [])
            for fqdn in rule.get("targetFqdns", [])
        }
        if allowed != required:
            raise ValueError("Runner HTTPS application rules differ from the declared FQDN allowlist")


def check_egress(network, runner, subscription):
    refs = runner["network"]
    _, region, name, subnet = refs["runner_subnet_ref"].split(".")
    declared = network.get("spokes", {}).get(region, {}).get(name, {})
    egress = declared.get("egress")
    hub_ref = declared.get("hub_ref")
    spoke_mode = declared.get("egress_mode", "none")
    if spoke_mode != "none" and subnet in declared.get("egress_subnet_keys", declared.get("subnets", {})):
        if spoke_mode == "azure_firewall":
            hub_region, _, hub_name = hub_ref.rpartition(".")
            hub = network["hubs"][hub_region or declared.get("hub_region", region)][hub_name]
            egress = {"mode": spoke_mode, "azure_firewall": hub["firewall"]}
        else:
            egress = {"mode": spoke_mode}
    if hub_ref and declared.get("subnets", {}).get(subnet, {}).get("route_via_firewall", declared.get("route_via_firewall")):
        hub_region, _, hub_name = hub_ref.rpartition(".")
        hub_region = hub_region or declared.get("hub_region", region)
        egress = network["hubs"][hub_region][hub_name].get("egress", egress)
    if egress is not None and egress["mode"] != "azure_firewall":
        print(f"Runner subnet {refs['runner_subnet_ref']}: egress.mode={egress['mode']}")
        return
    print(f"Runner subnet {refs['runner_subnet_ref']}: egress.mode=azure_firewall")
    profile = network["runner_egress_profiles"][refs["egress_profile_ref"]]
    for category, required in {
        "github": {"github.com", "api.github.com", "*.actions.githubusercontent.com", "codeload.github.com", "*.blob.core.windows.net"},
        "azure": {"login.microsoftonline.com", "management.azure.com"},
        "terraform": {"registry.terraform.io", "releases.hashicorp.com"},
    }.items():
        if not required <= set(profile["https"][category]):
            raise ValueError(f"Missing required {category} FQDNs")
    if not {"privatelink.vaultcore.azure.net", "privatelink.blob.core.windows.net",
            "privatelink.queue.core.windows.net", "privatelink.table.core.windows.net",
            "privatelink.azurewebsites.net"} <= set(profile["private_dns"]):
        raise ValueError("Incomplete private DNS egress profile")
    external = network.get("external_runner_spokes", {}).get(f"spokes.{region}.{name}")
    if external:
        if subnet not in external["subnets"]:
            raise ValueError("Unknown external runner subnet")
        subnet_id = (f"/subscriptions/{subscription}/resourceGroups/{external['resource_group_name']}"
                     f"/providers/Microsoft.Network/virtualNetworks/{external['name']}/subnets/{subnet}")
        props = azure_get(subnet_id, "2025-03-01")["properties"]
        route_table = azure_get(props["routeTable"]["id"], "2025-03-01")["properties"]
        firewall = azure_get(profile["firewall_id"], "2025-03-01")["properties"]
        firewall_ips = {ip["properties"]["privateIPAddress"] for ip in firewall["ipConfigurations"]}
        if firewall["firewallPolicy"]["id"].lower() != profile["firewall_policy_id"].lower() or not any(
            r["properties"]["addressPrefix"] == "0.0.0.0/0" and r["properties"]["nextHopType"] == "VirtualAppliance"
            and r["properties"]["nextHopIpAddress"] in firewall_ips for r in route_table["routes"]
        ):
            raise ValueError("External runner subnet is missing its firewall default route")
        prefixes = props.get("addressPrefixes") or [props["addressPrefix"]]
        check_firewall_rules(profile, prefixes)
        return
    if egress is not None:
        if not declared["enabled"] or (egress is declared.get("egress") and subnet not in egress.get("subnet_names", [])):
            raise ValueError("Runner subnet is not routed through its declared Azure Firewall")
        prefixes = declared["subnets"][subnet]["address_prefixes"]
        for prefix in prefixes:
            domains = {fqdn for rule in egress["azure_firewall"]["egress_fqdn_allowlist"].values()
                       if prefix in rule["source_cidrs"] for fqdn in rule["fqdns"]}
            if domains != set().union(*map(set, profile["https"].values())):
                raise ValueError("Configured Azure Firewall FQDNs differ from the runner profile")
        check_firewall_rules(profile, prefixes)
        return
    spoke = network["spokes"][region][name]
    hub = spoke["hub_ref"].split(".")
    hub_region, hub_name = (region, hub[0]) if len(hub) == 1 else hub
    hub_config = network["hubs"][hub_region][hub_name]
    if (not spoke["enabled"] or not spoke["subnets"][subnet].get("route_via_firewall", spoke.get("route_via_firewall"))
            or not hub_config["enabled"] or not hub_config["enable_firewall"] or not hub_config["firewall_policy_id"]
            or profile["firewall_policy_id"] != hub_config["firewall_policy_id"]):
        raise ValueError("Runner subnet requires the enabled firewall and policy referenced by its egress profile")
    check_firewall_rules(profile, spoke["subnets"][subnet]["address_prefixes"])


def main(scope):
    config = load_scope_domains(ROOT, scope, require_values=True)
    for runner in config["platform_ops"].get("github_vmss_runners", {}).values():
        if runner.get("enabled"):
            check_runner(config, runner)


def check_runner(config, runner):
    global_config = config["global"]
    defaults = config["tenant"]["runner_defaults"] | global_config.get("runner_defaults", {})
    operations = defaults | runner
    network = config["network"]
    check_egress(network, runner, global_config["subscription_id"])
    key = runner["image_key"]
    gallery = config["compute_gallery"]
    if key in config.get("image_definitions", {}):
        image = (f"/subscriptions/{global_config['subscription_id']}/resourceGroups/{gallery['resource_group']}"
                 f"/providers/Microsoft.Compute/galleries/{gallery['name']}/images/{key}")
    else:
        image = gallery["images"][key]["definition_id"]
    version = runner["image_version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Expected a pinned Gallery version")
    image_version = azure_get(f"{image}/versions/{version}", "2025-04-01")
    check_image_age(image_version["properties"]["publishingProfile"]["publishedDate"],
                    operations["max_image_age_days"], datetime.now(timezone.utc))
    monitoring = runner["monitoring"]
    for table in ("FunctionAppLogs", monitoring["diagnostics_table"], monitoring["admin_audit_table"]):
        target = f"{monitoring['workspace_id']}/tables/{table}"
        properties = azure_get(target, "2022-10-01")["properties"]
        if properties["retentionInDays"] != operations["log_retention_days"]:
            raise ValueError(f"Retention mismatch for {table}")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (KeyError, ValueError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Runner operational readiness blocked ({type(exc).__name__})")
