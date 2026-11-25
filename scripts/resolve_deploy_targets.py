"""Resolve enabled YAML components to Terraform addresses."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re

import yaml

from environment_config import load_config


ROOT = Path(__file__).resolve().parents[1]
STACKS = (
    "00-tenant-identity-sec", "01-tenant-intune-mgmt", "02-network",
    "03-platform-ops", "04-avd", "05-w365",
)
REGIONS = ("westeurope", "northeurope")


@dataclass
class Target:
    kind: str
    region: str
    name: str
    enabled: bool
    addresses: list[str]


def indexed(address, key):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z][A-Za-z0-9-]*)*", key):
        raise ValueError(f"Invalid Terraform instance key: {key}")
    return f'{address}["{key}"]'


def regional(config, kind, address):
    for region, items in config.get(kind, {}).items():
        for name, settings in items.items():
            key = f"{region}.{name}"
            yield Target(kind, region, name, settings.get("enabled") is True, [indexed(address, key)]), settings


def network_targets(network):
    groups = network.get("security_groups", {})
    for target, group in regional(network, "security_groups", "unused"):
        key = f"{target.region}.{target.name}"
        module = indexed("module.network_security", target.region)
        target.addresses = [indexed(f"{module}.azurerm_network_security_group.this", key)]
        target.addresses.extend(
            indexed(f"{module}.azurerm_network_security_rule.this", f"{key}.{name}")
            for name in group["rules"]
        )
        yield target
    for kind in ("hubs", "spokes"):
        for target, settings in regional(network, kind, f"module.{kind}"):
            key = f"{target.region}.{target.name}"
            module = target.addresses[0]
            for name, subnet in settings.get("subnets", {}).items():
                group = groups.get(target.region, {}).get(subnet.get("nsg_ref"), {})
                if group.get("enabled") is True:
                    address = f"{module}.module.subnet_security.azurerm_subnet_network_security_group_association.this"
                    target.addresses.append(indexed(address, f"{key}.{name}"))
            if kind == "hubs":
                for service, module_name in (("firewall", "hub_firewall"), ("nva", "hub_nva"), ("vpn_gateway", "hub_vpn")):
                    definition = settings.get("azure_firewall", settings.get(service, {})) if service == "firewall" else settings.get(service, {})
                    if definition.get("enabled") is True:
                        target.addresses.append(indexed(f"module.{module_name}", key))
                if settings.get("nat_gateway", {}).get("enabled") is True and settings["nat_gateway"].get("subnet_keys"):
                    target.addresses.append(indexed("module.selected_nat", f"hubs.{key}"))
            elif settings.get("hub_ref"):
                target.addresses.extend(indexed(f"azurerm_virtual_network_peering.{name}", key)
                                        for name in ("spoke_to_hub", "hub_to_spoke"))
                mode = settings.get("egress_mode")
                if mode == "nat_gateway":
                    target.addresses.append(indexed("module.selected_nat", f"spokes.{key}"))
                if mode in {"azure_firewall", "nva"}:
                    target.addresses.extend(f'{name}["{key}/{subnet}"]'
                                            for name in ("azurerm_subnet_route_table_association.spoke_appliance",)
                                            for subnet in settings.get("egress_subnet_keys", settings.get("subnets", {})))
                if settings.get("route_via_firewall") or any(
                    subnet.get("route_via_firewall") for subnet in settings.get("subnets", {}).values()
                ):
                    for subnet, definition in settings.get("subnets", {}).items():
                        if definition.get("route_via_firewall", settings.get("route_via_firewall", False)):
                            target.addresses.append(f'azurerm_subnet_route_table_association.spoke_firewall["{key}/{subnet}"]')
            yield target


def candidates(config, stack):
    stage = stack[:2]
    if stage == "00":
        tenant = config["stacks"]["tenant_identity_sec"]
        yield Target("identity", "", "conditional-access", tenant.get("enabled") is True,
                     ["module.conditional_access[0]"])
    elif stage == "01":
        tenant = config["stacks"]["tenant_intune_mgmt"]
        active = tenant.get("enabled") is True
        yield Target("intune", "", "templates", active, ["module.intune[0]"])
        host = tenant.get("host_configuration", {})
        for name, profile in host.get("profiles", {}).items():
            addresses = [indexed("msgraph_resource_action.host_assignments", name)]
            if not (profile.get("existing_profile_id") or profile.get("profile_id")):
                addresses.append(indexed("msgraph_resource.host_profile", name))
            yield Target("profiles", "", name, active and host.get("enabled") is True and profile.get("enabled") is True, addresses)
    elif stage == "02":
        yield from network_targets(config["network"])
    elif stage == "03":
        for vms in config["compute_vms"].values():
            for name, settings in vms.items():
                ref = settings.get("spoke_ref") or settings.get("hub_ref", "")
                yield Target("virtual_machines", ref.split(".")[0], name, settings.get("enabled") is True,
                             [indexed("module.virtual_machines", name)])
        platform = config["platform_ops"]
        for name, address in (("ai", "ai"), ("logging", "logging"), ("operations", "operations")):
            enabled = platform.get("enabled") is True and platform.get(name, {}).get("enabled") is True
            if name == "operations":
                enabled = enabled and platform.get("logging", {}).get("enabled") is True
            yield Target("platform_ops", config["global"]["location"], name, enabled, [f"module.{address}[0]"])
    elif stage == "04":
        for kind in ("hostpools", "appgroups", "workspaces"):
            for target, settings in regional(config["avd"], kind, f"module.{kind}"):
                if kind == "hostpools":
                    key = f"{target.region}.{target.name}"
                    if settings.get("fslogix", {}).get("enabled") is True:
                        target.addresses.extend(indexed(address, key) for address in ("module.fslogix", "azurerm_private_endpoint.fslogix"))
                    if settings.get("scaling_plan", {}).get("enabled") is True:
                        target.addresses.append(indexed("azurerm_virtual_desktop_scaling_plan.hostpool", key))
                yield target
    elif stage == "05":
        for kind, module in (("provisioning_policies", "policies"), ("user_settings_policies", "user_settings")):
            for target, _ in regional(config["w365"], kind, f"module.{module}"):
                yield target


def resolve(root, scope, stack, region, component):
    tenant_stack = stack in STACKS[:2]
    if tenant_stack != (scope == "tenant"):
        raise ValueError("The scope and stack do not match")
    if tenant_stack and region != "all":
        raise ValueError("Tenant stacks have no regional rollout selector")
    if region == component == "all":
        return []
    if not re.fullmatch(r"[a-z0-9_.-]+", component):
        raise ValueError("Invalid component selector")
    config = load_config(root / "environments" / scope)
    if config["global"]["environment"] != scope:
        raise ValueError("The selected YAML scope does not match")
    matches = []
    for target in candidates(config, stack):
        if region != "all" and region != target.region:
            continue
        aliases = {target.name, f"{target.kind}.{target.name}"}
        if target.region:
            aliases.update((f"{target.region}.{target.name}", f"{target.kind}.{target.region}.{target.name}"))
        if component == "all" or component in aliases:
            matches.append(target)
    if not matches:
        raise ValueError(f"No component matches {region}/{component} in {scope}/{stack}")
    if component != "all" and len(matches) != 1:
        raise ValueError("Ambiguous component. Use kind.region.key, or kind.key for a nonregional component")
    enabled = [target for target in matches if target.enabled]
    if not enabled:
        raise ValueError(f"{region}/{component} is disabled in {scope}/{stack}")
    return [f"-target={address}" for address in sorted({address for target in enabled for address in target.addresses})]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, choices=("tenant", "test", "prod"))
    parser.add_argument("--stack", required=True, choices=STACKS)
    parser.add_argument("--region", choices=("all", *REGIONS), default="all")
    parser.add_argument("--component", default="all")
    args = parser.parse_args(argv)
    try:
        for flag in resolve(ROOT, args.scope, args.stack, args.region, args.component):
            print(flag)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
