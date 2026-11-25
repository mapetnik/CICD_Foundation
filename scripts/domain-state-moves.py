"""Emit Terraform moved blocks for the previous domain state layout."""

import argparse
import json
from pathlib import Path
import re
import sys


MODULE = re.compile(r'^module[.](\w+)\["([^"]+)"\](?:[.]|$)')
TOKEN = re.compile(r"[a-z][a-z0-9_-]*")


def moves(domain, resources):
    result = {}

    if domain == "network" and any(
        resource.get("mode") == "managed" and resource.get("module", "").startswith("module.virtual_machines[")
        for resource in resources
    ):
        raise ValueError("Transfer existing Windows VM state to Platform Ops before planning Network.")

    def add(address, module_or_type, new_key):
        result[address] = f'{module_or_type}[{json.dumps(new_key)}]'

    module_names = {
        "avd": {"hostpool": "hostpools", "appgroup": "appgroups", "workspace": "workspaces", "fslogix": "fslogix"},
        "w365": {"policy": "policies", "storage": "storage"},
        "network": {},
    }
    root_types = {
        "network": {"azurerm_virtual_network_peering", "azurerm_route_table", "azurerm_subnet_route_table_association"},
        "avd": {"azurerm_virtual_desktop_scaling_plan", "azurerm_private_endpoint"},
        "w365": set(),
    }

    for resource in resources:
        module = resource.get("module")
        if module:
            match = MODULE.match(module)
            if not match:
                continue
            name, key = match.groups()
            parts = key.split("/")
            if not all(TOKEN.fullmatch(part) for part in parts):
                continue
            if domain == "network" and name == "network" and len(parts) == 3 and parts[0] in {"hubs", "spokes"}:
                add(match[0].rstrip("."), f"module.{parts[0]}", ".".join(parts[1:]))
            elif len(parts) == 2 and name in module_names[domain]:
                add(match[0].rstrip("."), f"module.{module_names[domain][name]}", ".".join(parts))
        elif resource.get("type") in root_types[domain]:
            kind = f'{resource["type"]}.{resource["name"]}'
            for instance in resource["instances"]:
                key = instance.get("index_key")
                if not isinstance(key, str) or "/" not in key:
                    continue
                parts = key.removeprefix("spokes/").split("/")
                if len(parts) in (2, 3) and all(TOKEN.fullmatch(part) for part in parts):
                    add(f'{kind}[{json.dumps(key)}]', kind, ".".join(parts[:2]) + ("/" + parts[2] if len(parts) == 3 else ""))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("domain", choices=("network", "avd", "w365"))
    args = parser.parse_args()
    raw = sys.stdin.read()
    try:
        mapping = moves(args.domain, json.loads(raw)["resources"]) if raw.strip() else {}
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    generated = Path("domain-state-moves.generated.tf")
    if mapping:
        generated.write_text(
            "\n".join(f"moved {{\n  from = {old}\n  to   = {new}\n}}\n" for old, new in sorted(mapping.items())),
            encoding="utf-8",
        )
    else:
        generated.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
