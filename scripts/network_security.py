"""Validate declarative regional NSGs and direct subnet bindings."""

from ipaddress import ip_network
import re


PLATFORM_SUBNETS = {"GatewaySubnet": "vpn_gateway", "AzureFirewallSubnet": "firewall"}
REFERENCES = ("nsg_ref", "route_table_ref")


def validate_central_private_dns(config, stages):
    network = config.get("network", {})
    central = network.get("central_private_dns", {})
    enabled = central.get("enabled", False)
    if "02" in stages and central:
        if type(enabled) is not bool or central.get("subscription_ref", "platform") not in {"platform", "connectivity"}:
            raise ValueError("Central Private DNS requires an enabled flag and a supported subscription reference")
        if enabled:
            subscription = (network.get("connectivity", {}) if central.get("subscription_ref") == "connectivity"
                            else config["global"]).get("subscription_id", "")
            if (not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", subscription)
                    or not subscription.strip("0-") or not re.fullmatch(r"[A-Za-z0-9_.()-]+", central.get("resource_group_name", ""))
                    or "__" in central["resource_group_name"]):
                raise ValueError("Set a concrete central Private DNS resource group and subscription UUID")
    platform = config.get("platform_ops", {})
    ai = platform.get("ai", {})
    if "03" in stages and platform.get("enabled") and ai.get("enabled") and ai.get("require_central_private_dns") and not enabled:
        raise ValueError("Enable Network central Private DNS before deploying production AI")
    if "04" in stages and not enabled:
        for pools in config.get("avd", {}).get("hostpools", {}).values():
            for pool in pools.values():
                files = pool.get("fslogix", {})
                if pool.get("enabled") and files.get("enabled") and not files.get("private_dns_zone_id"):
                    raise ValueError("Enable Network central Private DNS or configure an explicit FSLogix zone ID")


def validate_rules(groups):
    for name, group in groups.items():
        if not re.fullmatch(r"nsg-[a-z0-9-]+", name) or type(group["enabled"]) is not bool:
            raise ValueError(f"{name}: expected an nsg-* key and boolean enabled flag")
        priorities = set()
        for rule in group["rules"].values():
            priority = rule["priority"]
            direction = rule["direction"]
            if (type(priority) is not int or not 100 <= priority <= 4096
                    or direction not in {"Inbound", "Outbound"}
                    or rule["access"] not in {"Allow", "Deny"}
                    or rule["protocol"] not in {"Tcp", "Udp", "Icmp", "Esp", "Ah", "*"}
                    or (direction, priority) in priorities):
                raise ValueError(f"{name}: invalid NSG action, protocol, direction or duplicate priority")
            priorities.add((direction, priority))
            for side in ("source", "destination"):
                value = rule[side]
                if isinstance(value, list) and value:
                    for cidr in value:
                        ip_network(cidr)
                elif not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{name}: {side} must be a service tag, address prefix or CIDR list")
            ports = rule["destination_ports"]
            if not isinstance(ports, list) or not ports or ("*" in ports and len(ports) != 1):
                raise ValueError(f"{name}: destination_ports must be a nonempty list")
            for port in ports:
                if port == "*":
                    continue
                if not isinstance(port, str) or not re.fullmatch(r"[0-9]{1,5}(-[0-9]{1,5})?", port):
                    raise ValueError(f"{name}: invalid destination port")
                bounds = [int(bound) for bound in port.split("-")]
                if bounds != sorted(bounds) or bounds[-1] > 65535:
                    raise ValueError(f"{name}: invalid destination port range")


def subnet_route_tables(vnet, groups, regional_tables):
    subnets = vnet.get("subnets", {})
    tables = vnet.get("route_tables", {}).copy()
    appliance_nsg = vnet.get("nva", {}).get("nsg_ref")
    if appliance_nsg is not None and appliance_nsg not in groups:
        raise ValueError(f"NVA subnet: dangling NSG reference {appliance_nsg}")
    for name, service in PLATFORM_SUBNETS.items():
        for settings in (subnets.get(name, {}), vnet.get(service, {}), vnet.get("azure_firewall", {}) if service == "firewall" else {}):
            if any(settings.get(ref) is not None for ref in REFERENCES):
                raise ValueError(f"{name} cannot declare NSG or route table references")
    for name, subnet in subnets.items():
        group = subnet.get("nsg_ref")
        ref = subnet.get("route_table_ref")
        if group is not None and group not in groups:
            raise ValueError(f"{name}: dangling NSG reference {group}")
        if ref is not None:
            if ref not in tables and ref not in regional_tables:
                raise ValueError(f"{name}: dangling route table reference {ref}")
            table = tables[ref] if ref in tables else regional_tables[ref]
            keys = table.get("subnet_keys", [])
            tables[ref] = table | {"subnet_keys": keys if name in keys else [*keys, name]}
    for table in tables.values():
        keys = table["subnet_keys"]
        if set(keys) & PLATFORM_SUBNETS.keys():
            raise ValueError("GatewaySubnet and AzureFirewallSubnet cannot use route tables")
        if "AzureBastionSubnet" in keys and any(route["address_prefix"] == "0.0.0.0/0" for route in table["routes"]):
            raise ValueError("AzureBastionSubnet cannot use a route table containing an IPv4 default route")
    return tables
