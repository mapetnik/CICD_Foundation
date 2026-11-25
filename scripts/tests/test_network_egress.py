import copy
from ipaddress import ip_address, ip_network
from pathlib import Path
import runpy
import sys
import unittest

import yaml

from scripts.environment_config import load_config


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
CONTRACT = runpy.run_path(str(ROOT / "scripts/validate-network-egress.py"))
READINESS = runpy.run_path(str(ROOT / "scripts/runner-operational-readiness.py"))


class NetworkEgressTest(unittest.TestCase):
    def test_environment_hub_templates_default_all_services_off(self):
        for scope in ("test", "prod"):
            network = load_config(ROOT / f"environments/{scope}/01-network")["network"]
            for region in network["hubs"].values():
                for hub in region.values():
                    for name in ("azure_firewall", "nat_gateway", "nva", "vpn_gateway", "bastion"):
                        self.assertIs(hub[name]["enabled"], False)
                    CONTRACT["validate_hub"](hub)

    def test_all_enabled_hub_services_validate(self):
        network = yaml.safe_load((ROOT / "tests/fixtures/network-hub-services.yaml").read_text(encoding="utf-8"))["network"]
        hub = network["hubs"]["westeurope"]["hub-1"]
        for instance in network["hubs"]["westeurope"].values():
            CONTRACT["validate_hub"](instance)
        for spoke in network["spokes"]["westeurope"].values():
            CONTRACT["validate_spoke"](spoke, "westeurope", network["hubs"])
        for service, field, value in (("nat_gateway", "public_ip_count", 0), ("nva", "enable_ip_forwarding", False)):
            invalid = copy.deepcopy(hub if service != "nva" else network["hubs"]["westeurope"]["hub-2"])
            invalid[service][field] = value
            with self.subTest(service=service), self.assertRaises(ValueError):
                CONTRACT["validate_hub"](invalid)

    def test_reserved_firewall_and_vpn_subnet_sizes(self):
        network = yaml.safe_load((ROOT / "tests/fixtures/network-hub-services.yaml").read_text(encoding="utf-8"))["network"]
        for service, cidr, name in (("firewall", "10.10.0.64/27", "AzureFirewallSubnet"),
                                     ("vpn_gateway", "10.10.0.0/28", "GatewaySubnet")):
            hub = copy.deepcopy(network["hubs"]["westeurope"]["hub-1"])
            hub[service]["subnet_prefix"] = cidr
            with self.subTest(service=service), self.assertRaisesRegex(ValueError, name):
                CONTRACT["validate_hub"](hub)

    def test_spokes_reject_disabled_hub_service(self):
        network = yaml.safe_load((ROOT / "tests/fixtures/network-hub-services.yaml").read_text(encoding="utf-8"))["network"]
        network["hubs"]["westeurope"]["hub-1"]["firewall"]["enabled"] = False
        spoke = network["spokes"]["westeurope"]["firewall"]
        with self.assertRaisesRegex(ValueError, "enabled hub"):
            CONTRACT["validate_spoke"](spoke, "westeurope", network["hubs"])

    def test_each_mode_requires_only_its_active_settings(self):
        base = {"address_space": ["10.12.0.0/24"], "subnets": {
            "workload": {"address_prefixes": ["10.12.0.0/26"]},
        }}
        configurations = (
            {"mode": "none", "nva": {"subnet_cidr": "unused"}},
            {"mode": "nat_gateway", "subnet_names": ["workload"]},
            {"mode": "azure_firewall", "azure_firewall": {
                "subnet_cidr": "10.12.0.64/26",
                "egress_fqdn_allowlist": {"github": {"source_cidrs": ["10.12.0.0/26"], "fqdns": ["api.github.com"]}},
            }},
            {"mode": "nva", "nva": {"vendor": "custom", "subnet_name": "nva", "subnet_cidr": "10.12.0.64/27",
                                   "vm_size": "sku", "admin_username": "admin", "ssh_public_key": "public-key",
                                   "source_cidrs": ["10.12.0.0/26"], "image_id": "image"}},
        )
        for config in configurations:
            with self.subTest(mode=config["mode"]):
                self.assertEqual(CONTRACT["validate_egress"](base | {"egress": config}), config["mode"])
                if config["mode"] != "none":
                    with self.assertRaises((KeyError, ValueError)):
                        CONTRACT["validate_egress"](base | {"egress": {"mode": config["mode"]}})

    def test_environment_vnet_and_subnet_cidrs(self):
        for scope in ("test", "prod"):
            vnet_prefixes = []
            network = load_config(ROOT / f"environments/{scope}/01-network")["network"]
            for kind, mask in (("hubs", 23), ("spokes", 24)):
                for region, vnets in network[kind].items():
                    for name, vnet in vnets.items():
                        with self.subTest(scope=scope, kind=kind, region=region, name=name):
                            parents = [ip_network(cidr) for cidr in vnet["address_space"]]
                            self.assertTrue(parents)
                            for parent in parents:
                                self.assertEqual((parent.version, parent.prefixlen), (4, mask))
                                self.assertFalse(any(parent.overlaps(other) for other in vnet_prefixes))
                                vnet_prefixes.append(parent)
                            subnets = [prefix for subnet in vnet["subnets"].values()
                                       for prefix in subnet["address_prefixes"]]
                            if kind == "hubs":
                                subnets.extend(vnet[service]["subnet_prefix"]
                                               for service in ("azure_firewall", "nva", "vpn_gateway"))
                                management = vnet["azure_firewall"].get("management_subnet_prefix")
                                if management is not None:
                                    subnets.append(management)
                                self.assertIn(ip_address(vnet["nva"]["private_ip_address"]),
                                              ip_network(vnet["nva"]["subnet_prefix"]))
                            for settings in vnet.get("egress", {}).values():
                                if isinstance(settings, dict) and settings.get("subnet_cidr") is not None:
                                    subnets.append(settings["subnet_cidr"])
                            CONTRACT["check_cidrs"](vnet["address_space"], subnets)
            if scope == "test":
                self.assertEqual(network["spokes"]["westeurope"]["spoke-2"]["address_space"], ["10.10.4.0/24"])

    def test_readiness_non_firewall_modes_do_not_need_firewall_settings(self):
        runner = {"network": {"runner_subnet_ref": "spokes.westeurope.spoke-1.runners"}}
        for mode in ("none", "nat_gateway", "nva"):
            with self.subTest(mode=mode):
                network = {"spokes": {"westeurope": {"spoke-1": {"egress": {"mode": mode}}}}}
                READINESS["check_egress"](network, runner, "")

    def test_numbered_bootstrap_paths(self):
        scripts = ("00-bootstrap-all", "01-setup-azure-backend", "02-setup-github-oidc",
                   "03-setup-github-repo", "04-setup-runner-rbac")
        root = ROOT / "bootstrap"
        orchestrator = (root / f"{scripts[0]}.sh").read_text(encoding="utf-8")
        for script in scripts:
            self.assertTrue((root / f"{script}.sh").read_text(encoding="utf-8").startswith("#!/usr/bin/env bash"))
            self.assertFalse((root / f"{script[3:]}.sh").exists())
        positions = [orchestrator.index(f"${{SCRIPT_DIR}}/{script}.sh") for script in scripts[1:4]]
        self.assertEqual(positions, sorted(positions))
