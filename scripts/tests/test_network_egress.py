import copy
from pathlib import Path
import runpy
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
CONTRACT = runpy.run_path(str(ROOT / "scripts/validate-network-egress.py"))
READINESS = runpy.run_path(str(ROOT / "scripts/runner-operational-readiness.py"))


class NetworkEgressTest(unittest.TestCase):
    def test_environment_hub_templates_default_all_services_off(self):
        for scope in ("test", "prod"):
            path = ROOT / f"environments/{scope}/01-network.yaml"
            network = yaml.safe_load(path.read_text(encoding="utf-8"))["network"]
            for region in network["hubs"].values():
                for hub in region.values():
                    for name in ("firewall", "nat_gateway", "nva", "vpn_gateway"):
                        self.assertIs(hub[name]["enabled"], False)
                    CONTRACT["validate_hub"](hub)

    def test_all_enabled_hub_services_validate(self):
        network = yaml.safe_load((ROOT / "tests/fixtures/network-hub-services.yaml").read_text(encoding="utf-8"))["network"]
        hub = network["hubs"]["westeurope"]["hub-1"]
        CONTRACT["validate_hub"](hub)
        for spoke in network["spokes"]["westeurope"].values():
            CONTRACT["validate_spoke"](spoke, "westeurope", network["hubs"])
        for service, field, value in (("nat_gateway", "public_ip_count", 0), ("nva", "enable_ip_forwarding", False)):
            invalid = copy.deepcopy(hub)
            invalid[service][field] = value
            with self.subTest(service=service), self.assertRaises(ValueError):
                CONTRACT["validate_hub"](invalid)

    def test_reserved_firewall_and_vpn_subnet_sizes(self):
        network = yaml.safe_load((ROOT / "tests/fixtures/network-hub-services.yaml").read_text(encoding="utf-8"))["network"]
        for service, cidr, name in (("firewall", "10.40.2.0/27", "AzureFirewallSubnet"),
                                     ("vpn_gateway", "10.40.4.0/28", "GatewaySubnet")):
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
        base = {"address_space": ["10.10.2.0/24"], "subnets": {
            "workload": {"address_prefixes": ["10.10.2.160/27"]},
        }}
        configurations = (
            {"mode": "none", "nva": {"subnet_cidr": "unused"}},
            {"mode": "nat_gateway", "subnet_names": ["workload"]},
            {"mode": "azure_firewall", "azure_firewall": {
                "subnet_cidr": "10.10.2.192/26",
                "egress_fqdn_allowlist": {"github": {"source_cidrs": ["10.10.2.160/27"], "fqdns": ["api.github.com"]}},
            }},
            {"mode": "nva", "nva": {"vendor": "custom", "subnet_name": "nva", "subnet_cidr": "10.10.2.192/27",
                                   "vm_size": "sku", "admin_username": "admin", "ssh_public_key": "public-key",
                                   "source_cidrs": ["10.10.2.160/27"], "image_id": "image"}},
        )
        for config in configurations:
            with self.subTest(mode=config["mode"]):
                self.assertEqual(CONTRACT["validate_egress"](base | {"egress": config}), config["mode"])
                if config["mode"] != "none":
                    with self.assertRaises((KeyError, ValueError)):
                        CONTRACT["validate_egress"](base | {"egress": {"mode": config["mode"]}})

    def test_test_vnet_segments_and_reserved_nva_do_not_overlap(self):
        network = yaml.safe_load((ROOT / "environments/test/01-network.yaml").read_text(encoding="utf-8"))["network"]
        spoke = network["spokes"]["westeurope"]["spoke-1"]
        subnets = {name: subnet["address_prefixes"][0] for name, subnet in spoke["subnets"].items()}
        expanded = subnets | {spoke["egress"]["nva"]["subnet_name"]: spoke["egress"]["nva"]["subnet_cidr"]}
        self.assertEqual(spoke["address_space"], ["10.10.2.0/24"])
        self.assertEqual(expanded, {
            f"we-test-snet-{name}": f"10.10.2.{offset}/27"
            for name, offset in zip(("endpoints", "frontend", "functions", "applayer", "backend", "runners", "nva"),
                                    (0, 32, 64, 96, 128, 160, 192), strict=True)
        })
        CONTRACT["check_cidrs"](spoke["address_space"], expanded.values())
        duplicate = copy.deepcopy(spoke)
        duplicate["subnets"]["overlap"] = {"address_prefixes": ["10.10.2.164/30"]}
        with self.assertRaisesRegex(ValueError, "overlap"):
            CONTRACT["validate_egress"](duplicate)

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
