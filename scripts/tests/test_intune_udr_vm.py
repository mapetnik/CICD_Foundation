from pathlib import Path
import runpy
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
NETWORK = runpy.run_path(str(ROOT / "scripts/validate-network-egress.py"))
INTUNE = runpy.run_path(str(ROOT / "scripts/validate-cloud-pc-steering.py"))


def load(path):
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


class IntuneUdrVmTest(unittest.TestCase):
    def test_all_eight_profiles_use_concrete_26h2_names(self):
        host = load("environments/tenant/02-intune-endpoints.yaml")["stacks"]["tenant_intune_mgmt"]["host_configuration"]
        INTUNE["validate_tenant"](host)
        self.assertEqual(len(host["profiles"]), 8)
        for profile in host["profiles"].values():
            self.assertIn("26H2", profile["profile_name"])
            self.assertEqual(profile["baseline_version"], profile["feature_update_target_version"])
            self.assertIsNone(profile["existing_profile_id"])
            self.assertNotIn("profile_id", profile)
            self.assertIs(profile["enabled"], False)

    def test_udr_appliance_route_requires_ip_and_exclusive_binding(self):
        route = {"name": "default", "address_prefix": "0.0.0.0/0", "next_hop_type": "VirtualAppliance"}
        table = {"enabled": True, "subnet_keys": ["workload"], "routes": [route]}
        vnet = {"subnets": {"workload": {}}, "route_tables": {"udr-main": table}}
        with self.assertRaisesRegex(ValueError, "next-hop IP"):
            NETWORK["validate_route_tables"](vnet)
        route["next_hop_in_ip_address"] = "10.0.0.4"
        NETWORK["validate_route_tables"](vnet)
        vnet["route_tables"]["udr-duplicate"] = table.copy()
        with self.assertRaisesRegex(ValueError, "already has a route table"):
            NETWORK["validate_route_tables"](vnet)

    def test_dc_defaults_are_dormant_and_match_the_identity_subnet(self):
        for scope in ("test", "prod"):
            network = load(f"environments/{scope}/01-network.yaml")["network"]
            NETWORK["validate_virtual_machines"](network)
            dc = network["virtual_machines"]["dc-01"]
            self.assertIs(dc["enabled"], False)
            self.assertIs(dc["auto_shutdown"]["enabled"], scope == "test")
            self.assertEqual(dc["subnet_key"], f"we-{scope}-snet-identity")
            self.assertEqual(dc["data_disks"][0]["caching"], "None")
            dc["data_disks"][0]["caching"] = "ReadOnly"
            with self.assertRaisesRegex(ValueError, "uncached"):
                NETWORK["validate_virtual_machines"](network)

    def test_enabled_dc_requires_real_credentials_and_rejects_duplicate_ip(self):
        network = load("environments/test/01-network.yaml")["network"]
        host = network["hubs"]["westeurope"]["hub-1"]
        host["enabled"] = True
        dc = network["virtual_machines"]["dc-01"]
        dc["enabled"] = True
        with self.assertRaisesRegex(ValueError, "versioned Key Vault"):
            NETWORK["validate_virtual_machines"](network)
        fixture = load("tests/fixtures/windows-vm.yaml")
        dc.update(fixture | {"private_ip_address": dc["private_ip_address"]})
        NETWORK["validate_virtual_machines"](network)
        network["virtual_machines"]["dc-02"] = dc.copy()
        with self.assertRaisesRegex(ValueError, "Duplicate VM private IP"):
            NETWORK["validate_virtual_machines"](network)


class FoundationOrderTests(unittest.TestCase):
    def test_prod_dc_zonal_pair(self):
        import ipaddress

        network = yaml.safe_load((ROOT / "environments/prod/01-network.yaml").read_text(encoding="utf-8"))["network"]
        self.assertEqual(set(network["virtual_machines"]), {"dc-01", "dc-02"})
        for index, name in enumerate(("dc-01", "dc-02"), 1):
            vm = network["virtual_machines"][name]
            self.assertEqual(vm["zone"], str(index))
            self.assertEqual(vm["private_ip_address"], f"10.40.5.{index + 3}")
            self.assertIn(ipaddress.ip_address(vm["private_ip_address"]), ipaddress.ip_network("10.40.5.0/27"))
            self.assertFalse(vm["enabled"])
            self.assertFalse(vm["auto_shutdown"]["enabled"])
