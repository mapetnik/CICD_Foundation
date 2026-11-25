from pathlib import Path
import runpy
import sys
import unittest

from scripts.environment_config import load_config


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
NETWORK = runpy.run_path(str(ROOT / "scripts/validate-network-egress.py"))
INTUNE = runpy.run_path(str(ROOT / "scripts/validate-cloud-pc-steering.py"))


def load(path):
    return load_config(ROOT / path)


def load_vm_network(scope):
    config = load_config(ROOT / f"environments/{scope}")
    compute = config["compute_vms"]
    return config["network"] | {"virtual_machines": compute["domain_controllers"] | compute["management_hosts"]}


class IntuneUdrVmTest(unittest.TestCase):
    def test_all_eight_profiles_use_concrete_26h2_names(self):
        host = load("environments/tenant/01-intune-endpoints")["stacks"]["tenant_intune_mgmt"]["host_configuration"]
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
        route["next_hop_in_ip_address"] = "10.10.0.196"
        NETWORK["validate_route_tables"](vnet)
        vnet["route_tables"]["udr-duplicate"] = table.copy()
        with self.assertRaisesRegex(ValueError, "already has a route table"):
            NETWORK["validate_route_tables"](vnet)

    def test_dc_defaults_are_dormant_and_match_the_identity_subnet(self):
        for scope in ("test", "prod"):
            network = load_vm_network(scope)
            NETWORK["validate_virtual_machines"](network)
            dc = network["virtual_machines"]["dc-01"]
            self.assertIs(dc["enabled"], False)
            self.assertIs(dc["auto_shutdown"]["enabled"], scope == "test")
            self.assertEqual(dc["spoke_ref"], "westeurope.spoke-1")
            self.assertEqual(dc["subnet_key"], f"we-{scope}-snet-identity")
            self.assertEqual(dc["private_ip_address"], "10.10.2.4")
            address = dc["private_ip_address"]
            dc["private_ip_address"] = "192.0.2.4"
            with self.assertRaisesRegex(ValueError, "usable in its selected subnet"):
                NETWORK["validate_virtual_machines"](network)
            dc["private_ip_address"] = address
            self.assertEqual(dc["data_disks"][0]["caching"], "None")
            dc["data_disks"][0]["caching"] = "ReadOnly"
            with self.assertRaisesRegex(ValueError, "uncached"):
                NETWORK["validate_virtual_machines"](network)

    def test_enabled_dc_requires_real_credentials_and_rejects_duplicate_ip(self):
        network = load_vm_network("test")
        host = network["spokes"]["westeurope"]["spoke-1"]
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

        network = load_vm_network("prod")
        self.assertEqual(set(network["virtual_machines"]), {"dc-01", "dc-02"})
        for index, name in enumerate(("dc-01", "dc-02"), 1):
            vm = network["virtual_machines"][name]
            self.assertEqual(vm["zone"], str(index))
            self.assertEqual(vm["private_ip_address"], f"10.10.2.{index + 3}")
            self.assertIn(ipaddress.ip_address(vm["private_ip_address"]), ipaddress.ip_network("10.10.2.0/27"))
            self.assertFalse(vm["enabled"])
            self.assertFalse(vm["auto_shutdown"]["enabled"])
