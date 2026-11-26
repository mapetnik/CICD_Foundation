"""Validate the active egress contract and its subnet address plan."""

from ipaddress import ip_address, ip_network
from itertools import combinations
import json
import re
import sys
from urllib.parse import urlsplit

from environment_config import load_config
from network_security import subnet_route_tables, validate_rules


MODES = {"none", "nat_gateway", "azure_firewall", "nva"}
SERVICES = {"azure_firewall": "firewall", "nat_gateway": "nat_gateway", "nva": "nva"}
CAF_SUBNET = r"[a-z0-9]+(?:-[a-z0-9]+)+-snet-[a-z0-9]+(?:-[a-z0-9]+)*"
NEXT_HOP_TYPES = {"VirtualAppliance", "VnetLocal", "VirtualNetworkGateway", "Internet", "None"}


def validate_route_tables(vnet):
    subnets = vnet["subnets"]
    reserved = {name for name, subnet in subnets.items()
                if subnet.get("route_via_firewall", vnet.get("route_via_firewall", False))}
    local_egress = vnet.get("egress") or {}
    if local_egress.get("mode") in {"azure_firewall", "nva"}:
        reserved.update(local_egress.get("subnet_names", []))
    if vnet.get("egress_mode") in {"azure_firewall", "nva"}:
        reserved.update(vnet.get("egress_subnet_keys", subnets))
    for name, table in vnet.get("route_tables", {}).items():
        if not re.fullmatch(r"(?:udr|route)-[a-z0-9]+(?:-[a-z0-9]+)*", name) or type(table["enabled"]) is not bool:
            raise ValueError("Invalid route table name or enabled flag")
        if type(table.get("disable_bgp_route_propagation", False)) is not bool:
            raise ValueError("disable_bgp_route_propagation must be boolean")
        keys = table["subnet_keys"]
        if not isinstance(keys, list) or len(set(keys)) != len(keys) or not set(keys) <= subnets.keys():
            raise ValueError("Route table subnet keys must be unique known local subnets")
        routes = table["routes"]
        if not isinstance(routes, list) or len({r["name"] for r in routes}) != len(routes):
            raise ValueError("Routes must have a unique name per table")
        for route in routes:
            if not isinstance(route["address_prefix"], str) or not route["address_prefix"].strip():
                raise ValueError("Route requires an address prefix or Azure service tag")
            hop, address = route["next_hop_type"], route.get("next_hop_in_ip_address")
            if hop not in NEXT_HOP_TYPES or (hop != "VirtualAppliance" and address is not None):
                raise ValueError("An IP next hop is allowed only for VirtualAppliance")
            if hop == "VirtualAppliance":
                if not isinstance(address, str):
                    raise ValueError("VirtualAppliance requires a valid next-hop IP")
                ip_address(address)
        if table["enabled"]:
            if reserved.intersection(keys):
                raise ValueError("Subnet already has a route table association")
            reserved.update(keys)


def validate_virtual_machines(network):
    used = set()
    for name, vm in network.get("virtual_machines", {}).items():
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,14}", name) or type(vm["enabled"]) is not bool:
            raise ValueError("Windows VM requires a valid name and boolean enabled flag")
        if vm["os_type"] != "windows" or vm["role"] not in {"domain_controller", "windows_server"}:
            raise ValueError("Unsupported OS or VM role")
        if vm.get("zone") not in (None, "1", "2", "3"):
            raise ValueError("VM zone must be null or a string in 1, 2, 3")
        disks = vm["data_disks"]
        if len({d["lun"] for d in disks}) != len(disks):
            raise ValueError("VM data disk LUNs must be unique")
        if vm["role"] == "domain_controller" and (
            vm["private_ip_allocation"] != "Static" or vm["trusted_launch_enabled"] is not True
            or vm["encryption_at_host_enabled"] is not True or not any(
                d["lun"] == 0 and d["disk_size_gb"] >= 32 and d["caching"] == "None" for d in disks
            )
        ):
            raise ValueError("DC requires a static IP, Trusted Launch, host encryption and an uncached 32 GiB LUN 0")
        shutdown = vm["auto_shutdown"]
        if type(shutdown["enabled"]) is not bool or not re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", shutdown["time"]):
            raise ValueError("Invalid VM shutdown schedule")
        kind = "spokes" if vm.get("spoke_ref") is not None else "hubs"
        reference = vm["spoke_ref" if kind == "spokes" else "hub_ref"]
        region, name_in_region = reference.split(".")
        target = network[kind][region][name_in_region]
        subnet = target["subnets"][vm["subnet_key"]]
        if vm["private_ip_allocation"] == "Static":
            address = ip_address(vm["private_ip_address"])
            prefixes = [ip_network(prefix) for prefix in subnet["address_prefixes"]]
            if address.version != 4 or not any(address in prefix and
                  4 <= int(address) - int(prefix.network_address) < prefix.num_addresses - 1 for prefix in prefixes):
                raise ValueError("VM static IP must be usable in its selected subnet")
            key = (kind, reference, vm["subnet_key"], address)
            if key in used:
                raise ValueError("Duplicate VM private IP")
            used.add(key)
        elif vm["private_ip_allocation"] != "Dynamic" or vm.get("private_ip_address") is not None:
            raise ValueError("Dynamic allocation cannot specify a static IP")
        if not vm["enabled"]:
            continue
        if target["enabled"] is not True:
            raise ValueError("Enabled VM requires an enabled target VNet")
        vault = vm["admin_password_vault_id"]
        uri = validate_vault_secret(vm["admin_password_secret_uri"])
        if not re.fullmatch(r"/subscriptions/[0-9a-fA-F-]+/resourceGroups/[\w.()-]+/providers/Microsoft.KeyVault/vaults/[a-zA-Z0-9-]+", vault, re.I) or uri.netloc.lower() != vault.rsplit("/", 1)[1].lower() + ".vault.azure.net":
            raise ValueError("VM administrator secret must belong to the declared vault")
        if vm["role"] == "domain_controller":
            ad = vm["ad_ds_config"]
            if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", ad["domain_name"]):
                raise ValueError("Enabled DC requires a concrete AD domain name")
            validate_vault_secret(ad["safe_mode_admin_password_secret_uri"])


def validate_vault_secret(value):
    uri = urlsplit(value)
    if (uri.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9-]+[.]vault[.]azure[.]net", uri.netloc)
            or uri.query or uri.fragment or not re.fullmatch(r"/secrets/[A-Za-z0-9-]+/[a-fA-F0-9]{32}", uri.path)):
        raise ValueError("Expected a versioned Key Vault secret URI")
    return uri


def check_cidrs(address_space, prefixes):
    parents = [ip_network(cidr) for cidr in address_space]
    subnets = [ip_network(cidr) for cidr in prefixes]
    if any(not any(cidr.version == parent.version and cidr.subnet_of(parent) for parent in parents)
           for cidr in subnets):
        raise ValueError("Subnet outside the VNet address space")
    if any(left.overlaps(right) for left, right in combinations(subnets, 2)):
        raise ValueError("Subnet CIDRs overlap")


def required_strings(values, keys):
    if any(not isinstance(values.get(key), str) or not values[key].strip()
           or re.search(r"__[A-Z][A-Z0-9_]*__", values[key]) for key in keys):
        raise ValueError("Missing selected egress mode fields: " + ", ".join(keys))


def validate_egress(vnet):
    config = vnet["egress"]
    mode = config["mode"]
    subnets = vnet["subnets"]
    selected = config.get("subnet_names", [])
    if mode not in MODES or not isinstance(selected, list) or not set(selected) <= subnets.keys():
        raise ValueError("Invalid egress mode or workload subnet selection")
    if vnet.get("enable_firewall") or any(
        subnets[name].get("route_via_firewall", vnet.get("route_via_firewall", False)) for name in selected
    ):
        raise ValueError("Explicit egress conflicts with a legacy firewall or route")
    prefixes = [cidr for subnet in subnets.values() for cidr in subnet["address_prefixes"]]
    if mode in {"nat_gateway", "nva"} and config.get("prefix_length", 28) not in {28, 29, 30, 31}:
        raise ValueError("NAT Public IP Prefix must be /28 through /31")
    if mode == "nat_gateway" and not selected:
        raise ValueError("NAT Gateway requires workload subnet names")
    if mode == "azure_firewall":
        firewall = config["azure_firewall"]
        segment = ip_network(firewall["subnet_cidr"])
        if segment.version != 4 or segment.prefixlen > 26 or "AzureFirewallSubnet" in subnets:
            raise ValueError("Azure Firewall requires a dedicated IPv4 subnet of at least /26")
        prefixes.append(str(segment))
        tls = firewall.get("tls_inspection")
        if tls is not None:
            required_strings(tls, ("identity_id", "certificate_secret_id"))
        rules = firewall["egress_fqdn_allowlist"]
        if not rules:
            raise ValueError("Azure Firewall requires HTTPS application rules")
        for rule in rules.values():
            sources = [ip_network(cidr) for cidr in rule["source_cidrs"]]
            if not sources or any(cidr.prefixlen == 0 for cidr in sources) or not rule["fqdns"] or any(
                not re.fullmatch(r"(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+", fqdn)
                for fqdn in rule["fqdns"]
            ) or (rule.get("inspect_tls", False) and tls is None):
                raise ValueError("Invalid firewall source, FQDN or TLS inspection rule")
    if mode == "nva":
        nva = config["nva"]
        required_strings(nva, ("subnet_name", "subnet_cidr", "vendor", "vm_size", "admin_username", "ssh_public_key"))
        if nva["vendor"] not in {"fortigate", "paloalto", "opnsense", "custom"} or nva["subnet_name"] in subnets:
            raise ValueError("Invalid NVA vendor or dedicated subnet name")
        segment = ip_network(nva["subnet_cidr"])
        if segment.version != 4 or segment.prefixlen > 28:
            raise ValueError("NVA subnet must be IPv4 and at least /28")
        prefixes.append(str(segment))
        if bool(nva.get("image")) == bool(nva.get("image_id")):
            raise ValueError("Provide exactly one NVA image reference or image resource ID")
        if nva.get("image"):
            required_strings(nva["image"], ("publisher", "offer", "sku", "version"))
        if nva.get("marketplace_plan"):
            required_strings(nva["marketplace_plan"], ("publisher", "product", "name"))
        if nva.get("ha") is not None and not 1 <= nva["ha"]["probe_port"] <= 65535:
            raise ValueError("Invalid NVA HA health probe port")
        sources = [ip_network(cidr) for cidr in nva["source_cidrs"]]
        if not sources or any(cidr.prefixlen == 0 for cidr in sources):
            raise ValueError("NVA requires bounded workload CIDRs")
    check_cidrs(vnet["address_space"], prefixes)
    return mode


def validate_hub(hub):
    if "azure_firewall" in hub:
        hub = hub | {"firewall": hub["azure_firewall"]}
    mode = (hub.get("egress") or {}).get("mode")
    firewall = hub.get("firewall", {}).get("enabled") or hub.get("enable_firewall") or mode == "azure_firewall"
    if firewall and (hub.get("nva", {}).get("enabled") or mode == "nva"):
        raise ValueError("Azure Firewall and NVA cannot be enabled in the same hub")
    subnets = hub["subnets"]
    prefixes = [prefix for subnet in subnets.values() for prefix in subnet["address_prefixes"]]
    planned_prefixes = prefixes + [
        config[key]
        for service, keys in (
            ("firewall", ("subnet_prefix", "management_subnet_prefix")),
            ("nva", ("subnet_prefix",)),
            ("vpn_gateway", ("subnet_prefix",)),
        )
        for config in [hub.get(service) or {}]
        for key in keys if config.get(key)
    ]
    check_cidrs(hub["address_space"], planned_prefixes)
    for service in (*SERVICES.values(), "vpn_gateway"):
        config = hub.get(service, {"enabled": False})
        if type(config["enabled"]) is not bool:
            raise ValueError(f"{service}.enabled must be boolean")
        if not config["enabled"]:
            continue
        if service == "nat_gateway":
            public_ips, idle = config["public_ip_count"], config["idle_timeout_minutes"]
            if type(public_ips) is not int or not 1 <= public_ips <= 16 or type(idle) is not int or not 4 <= idle <= 120:
                raise ValueError("NAT requires 1-16 public IPs and 4-120 idle minutes")
            if not set(config["subnet_keys"]) <= subnets.keys():
                raise ValueError("NAT subnet_keys must reference local hub subnets")
            continue
        segment = ip_network(config["subnet_prefix"])
        prefixes.append(str(segment))
        if service == "firewall":
            if hub.get("enable_firewall") or (hub.get("egress") or {}).get("mode") == "azure_firewall":
                raise ValueError("Choose one Azure Firewall definition per hub")
            if config["sku_tier"] not in {"Basic", "Standard", "Premium"} or segment.version != 4 or segment.prefixlen > 26:
                raise ValueError("AzureFirewallSubnet requires IPv4 /26 or larger and a supported tier")
            tls = config.get("tls_inspection", {})
            if type(tls.get("enabled", False)) is not bool:
                raise ValueError("tls_inspection.enabled must be boolean")
            if tls.get("enabled"):
                if config["sku_tier"] != "Premium":
                    raise ValueError("TLS inspection requires Firewall Premium")
                required_strings(tls, ("identity_id", "key_vault_certificate_secret_id"))
            if config["sku_tier"] == "Basic":
                management = ip_network(config["management_subnet_prefix"])
                if management.version != 4 or management.prefixlen > 26:
                    raise ValueError("AzureFirewallManagementSubnet requires IPv4 /26 or larger")
                prefixes.append(str(management))
            validate_egress(hub | {"egress": {"mode": "azure_firewall", "azure_firewall": {
                "subnet_cidr": str(segment), "egress_fqdn_allowlist": config["egress_fqdn_allowlist"],
                "tls_inspection": {"identity_id": tls["identity_id"],
                                   "certificate_secret_id": tls["key_vault_certificate_secret_id"]} if tls.get("enabled") else None,
            }}})
        elif service == "nva":
            private_ip = ip_address(config["private_ip_address"])
            if (type(config["ha_enabled"]) is not bool or config["enable_ip_forwarding"] is not True
                    or not re.fullmatch(CAF_SUBNET, config["subnet_name"])
                    or private_ip not in segment or not 4 <= int(private_ip) - int(segment.network_address) < segment.num_addresses - 1):
                raise ValueError("NVA requires forwarding, a CAF subnet name and a usable private IP")
            if config["ha_enabled"] and private_ip in {segment[5], segment[6]}:
                raise ValueError("NVA address conflicts with HA backend or frontend")
            validate_egress(hub | {"egress": {"mode": "nva", "nva": config | {
                "subnet_cidr": str(segment), "image": config.get("marketplace_image"),
                "ha": {"probe_port": config["health_probe_port"]} if config["ha_enabled"] else None,
            }}})
        elif (segment.version != 4 or segment.prefixlen > 27 or config["type"] != "Vpn" or config["vpn_type"] != "RouteBased"
              or config["sku"] not in {"Basic", "VpnGw1", "VpnGw1AZ", "VpnGw2AZ"}
              or any(type(config[flag]) is not bool for flag in ("active_active", "enable_bgp"))
              or (config["sku"] == "Basic" and (config["active_active"] or config["enable_bgp"]))):
            raise ValueError("GatewaySubnet requires IPv4 /27 or larger and a supported route-based VPN configuration")
    check_cidrs(hub["address_space"], prefixes)


def validate_spoke(spoke, region, hubs):
    check_cidrs(spoke["address_space"], [
        prefix for subnet in spoke["subnets"].values() for prefix in subnet["address_prefixes"]
    ])
    mode = spoke["egress_mode"]
    if mode not in MODES:
        raise ValueError("Invalid spoke egress_mode")
    if mode == "none":
        return
    hub_ref = spoke["hub_ref"].split(".")
    hub_region, hub_name = (spoke.get("hub_region", region), hub_ref[0]) if len(hub_ref) == 1 else hub_ref
    hub = hubs[hub_region][hub_name]
    keys = spoke.get("egress_subnet_keys", list(spoke["subnets"]))
    if (hub["enabled"] is not True or hub.get("azure_firewall" if mode == "azure_firewall" and "azure_firewall" in hub else SERVICES[mode], {}).get("enabled") is not True or not keys
            or not set(keys) <= spoke["subnets"].keys() or spoke.get("egress") is not None
            or spoke.get("enable_firewall") or spoke.get("route_via_firewall")
            or any(s.get("route_via_firewall") for s in spoke["subnets"].values())):
        raise ValueError("Spoke egress requires the selected service on an enabled hub and distinct subnet associations")


def main(path):
    document = json.load(sys.stdin) if path == "-" else load_config(path)
    network = document["network"]
    groups = network.get("security_groups", {})
    regional_tables = network.get("route_tables", {})
    for region_groups in groups.values():
        validate_rules(region_groups)
    compute = document.get("compute_vms", {})
    if compute:
        controllers = compute["domain_controllers"]
        management = compute["management_hosts"]
        if controllers.keys() & management.keys():
            raise ValueError("Compute VM names must be unique across both configuration files")
        if any(vm["role"] != "domain_controller" for vm in controllers.values()) or any(
                vm["role"] != "windows_server" for vm in management.values()):
            raise ValueError("Place VMs in the fragment that matches their role")
        network = network | {"virtual_machines": controllers | management}
    try:
        validate_virtual_machines(network)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{path}: virtual_machines: {exc}") from exc
    for kind in ("hubs", "spokes"):
        for region, instances in (network.get(kind) or {}).items():
            for name, vnet in (instances or {}).items():
                try:
                    tables = subnet_route_tables(vnet, groups.get(region, {}), regional_tables.get(region, {}))
                    validate_route_tables(vnet | {"route_tables": tables})
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"{path}: {kind}.{region}.{name}: {exc}") from exc
                explicit = "egress_mode" in vnet or any(k in vnet for k in (*SERVICES.values(), "azure_firewall", "vpn_gateway"))
                if "egress" in vnet or explicit:
                    try:
                        bastion = vnet["subnets"].get("AzureBastionSubnet")
                        if bastion is not None:
                            prefixes = [ip_network(prefix) for prefix in bastion["address_prefixes"]]
                            if kind != "hubs" or len(prefixes) != 1 or prefixes[0].version != 4 or prefixes[0].prefixlen > 26:
                                raise ValueError("AzureBastionSubnet requires one IPv4 prefix of /26 or larger in a hub")
                        if explicit and any(
                            not re.fullmatch(CAF_SUBNET, name) and name != "AzureBastionSubnet" for name in vnet["subnets"]
                        ):
                            raise ValueError("Workload subnet names must use the CAF -snet- convention; Azure service subnets are created separately")
                        if kind == "hubs" and explicit:
                            validate_hub(vnet)
                        if kind == "spokes" and "egress_mode" in vnet:
                            validate_spoke(vnet, region, network.get("hubs", {}))
                        mode = validate_egress(vnet) if "egress" in vnet else vnet.get("egress_mode")
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ValueError(f"{path}: {kind}.{region}.{name}: {exc}") from exc
                    if mode:
                        print(f"{kind}.{region}.{name}: egress.mode={mode}")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except ValueError as exc:
        sys.exit(str(exc))
