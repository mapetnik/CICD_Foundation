from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_go_live_readiness import main as readiness
from environment_config import load_config
from network_security import subnet_route_tables, validate_rules
from placeholder_inventory import markdown
from resolve_deploy_targets import resolve


class EnterpriseRolloutTest(unittest.TestCase):
    def test_standard_network_routes_and_dns_catalog(self):
        gateway_prefixes = {
            "10.100.4.32/27", "10.100.2.32/27", "10.10.4.32/27", "10.10.2.32/27", "10.10.6.32/27",
        }
        expected_zones = {
            "privatelink-global.wvd.microsoft.com", "privatelink.wvd.microsoft.com",
            "privatelink.azure-automation.net", "privatelink.azurewebsites.net", "privatelink.blob.core.windows.net",
            "privatelink.file.core.windows.net", "privatelink.database.windows.net", "privatelink.vaultcore.azure.net",
            "privatelink.openai.azure.com", "privatelink.cognitiveservices.azure.com", "privatelink.search.windows.net",
        }
        for scope in ("test", "prod"):
            network = load_config(ROOT / "environments" / scope / "01-network")["network"]
            self.assertEqual(set(network["private_dns_zone_catalog"]), expected_zones)
            for region in ("westeurope", "northeurope"):
                for index in (1, 2):
                    tables = network["spokes"][region][f"spoke-{index}"]["route_tables"]
                    self.assertEqual(set(tables), {"route-no-internet", f"route-spoke{index}-to-any"})
                    for table in tables.values():
                        self.assertFalse(table["enabled"])
                        self.assertFalse(table["disable_bgp_route_propagation"])
                    self.assertEqual(tables["route-no-internet"]["routes"], [
                        {"name": "rt-no-internet", "address_prefix": "0.0.0.0/0", "next_hop_type": "None"},
                    ])
                    routes = tables[f"route-spoke{index}-to-any"]["routes"]
                    self.assertEqual({route["address_prefix"] for route in routes}, gateway_prefixes)
                    self.assertEqual({route["next_hop_type"] for route in routes}, {"VirtualNetworkGateway"})

    def test_second_instance_folders_keep_original_component_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scope = root / "environments/test"
            fixtures = (
                ("01-network/spokes/01-identity-shared-services/we/vnet-01", "spoke-1", "spoke-3", "vnet-02", "network", "spokes", "02-network"),
                ("06-avd/we/hp-01", "pool-finance", "pool-second", "hp-02", "avd", "hostpools", "04-avd"),
            )
            for relative, original, second, folder, domain, kind, stack in fixtures:
                path = scope / relative
                extra = path.with_name(folder)
                path.mkdir(parents=True)
                extra.mkdir()
                (path / "00.yaml").write_text(yaml.safe_dump(
                    {domain: {kind: {"westeurope": {original: {"enabled": True}}}}}), encoding="ascii")
                (extra / "00.yaml").write_text(yaml.safe_dump(
                    {domain: {kind: {"westeurope": {second: {"enabled": True}}}}}), encoding="ascii")
            (scope / "00-global.yaml").write_text("global: {environment: test}\n", encoding="ascii")
            for _, original, second, _, _, kind, stack in fixtures:
                first_target = resolve(root, "test", stack, "westeurope", original)
                second_target = resolve(root, "test", stack, "westeurope", second)
                self.assertEqual(first_target, [f'-target=module.{kind}["westeurope.{original}"]'])
                self.assertEqual(second_target, [f'-target=module.{kind}["westeurope.{second}"]'])

    def test_inventory_matches_every_source_token_and_generated_rows(self):
        token = re.compile(r"__[A-Z0-9]+(?:_[A-Z0-9]+)*__")
        sources = set()
        for directory in ("environments", "bootstrap"):
            for path in (ROOT / directory).rglob("*"):
                if path.is_file():
                    sources.update(token.findall(path.read_text(encoding="ascii")))
        inventory = (ROOT / "docs/placeholder-inventory.md").read_text(encoding="ascii")
        self.assertEqual(set(token.findall(inventory)), sources)
        self.assertEqual(inventory, markdown(ROOT))

    def test_readiness_lists_active_and_dormant_by_stage(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(readiness(["--scope", "all", "--stage", "03", "--list-placeholders"], root=ROOT), 0)
        listing = output.getvalue()
        self.assertIn("[DORMANT] test Stage 03", listing)
        self.assertIn("[ACTIVE] prod Stage 03", listing)
        self.assertIn("__TEST_VM_ADMIN_PASSWORD_SECRET_URI__", listing)
        self.assertNotIn("__TEST_NVA_PUBLISHER__", listing)
        self.assertNotIn("__TENANT_BREAK_GLASS_PRIMARY_UPN__", listing)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(readiness(["--scope", "test", "--stage", "02", "--list-placeholders"], root=ROOT), 0)
        self.assertIn("environments/test/01-network/hubs/we/03-edge.yaml", output.getvalue())

    def test_security_templates_are_dormant_and_all_references_resolve(self):
        expected = {"nsg-bastion", "nsg-frontend", "nsg-applayer", "nsg-backend", "nsg-identity",
                    "nsg-endpoints", "nsg-runners", "nsg-nva", "nsg-shared"}
        for scope in ("test", "prod"):
            network = load_config(ROOT / "environments" / scope / "01-network")["network"]
            for region, groups in network["security_groups"].items():
                with self.subTest(scope=scope, region=region):
                    self.assertEqual(set(groups), expected)
                    validate_rules(groups)
                    self.assertTrue(all(group["enabled"] is False for group in groups.values()))
                    routes = network.get("route_tables", {}).get(region, {})
                    for kind in ("hubs", "spokes"):
                        for vnet in network[kind][region].values():
                            for subnet in vnet["subnets"].values():
                                self.assertIn("nsg_ref", subnet)
                                self.assertIn("route_table_ref", subnet)
                            subnet_route_tables(vnet, groups, routes)

    def test_platform_subnet_guards_and_dangling_references(self):
        group = {"nsg-example": {}}
        routes = {"route-no-internet": {"routes": [{"address_prefix": "0.0.0.0/0"}]}}
        cases = (
            ("GatewaySubnet", {"nsg_ref": "nsg-example"}, "cannot declare"),
            ("AzureFirewallSubnet", {"route_table_ref": "route-no-internet"}, "cannot declare"),
            ("AzureBastionSubnet", {"route_table_ref": "route-no-internet"}, "default route"),
            ("workload", {"nsg_ref": "nsg-missing"}, "dangling NSG"),
            ("workload", {"route_table_ref": "route-missing"}, "dangling route"),
        )
        for subnet, settings, error in cases:
            with self.subTest(subnet=subnet, settings=settings), self.assertRaisesRegex(ValueError, error):
                subnet_route_tables({"subnets": {subnet: settings}}, group, routes)

    def test_split_fragments_resolve_forward_references_after_merge(self):
        path = ROOT / "environments/test/01-network/spokes/01-identity-shared-services/we/vnet-01"
        vnet_file, nsg_file, routing_file = (path / name for name in ("00-vnet.yaml", "01-nsg.yaml", "02-routing.yaml"))
        partial = load_config(vnet_file)["network"]["spokes"]["westeurope"]["spoke-1"]
        with self.assertRaisesRegex(ValueError, "dangling NSG reference"):
            subnet_route_tables(partial, {}, {})
        merged = load_config(routing_file, nsg_file, vnet_file)
        self.assertEqual(merged, load_config(path))
        network = merged["network"]
        groups = load_config(ROOT / "environments/test/01-network")["network"]["security_groups"]["westeurope"]
        routes = network.get("route_tables", {}).get("westeurope", {})
        vnet = network["spokes"]["westeurope"]["spoke-1"]
        self.assertIn("nsg-identity", groups)
        self.assertIn("we-test-snet-identity", subnet_route_tables(vnet, groups, routes)["route-no-internet"]["subnet_keys"])

    def test_split_fragments_reject_duplicates_in_file_and_across_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            vnet = path / "00-vnet.yaml"
            routing = path / "02-routing.yaml"
            vnet.write_text("network: {spokes: {enabled: false, enabled: true}}\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "duplicate YAML key"):
                load_config(path)
            vnet.write_text("network: {spokes: {enabled: false}}\n", encoding="ascii")
            routing.write_text("network: {spokes: {enabled: false}}\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, r"02-routing.yaml: duplicate configuration path network\.spokes\.enabled"):
                load_config(routing, vnet)

    def test_rollout_resolves_one_hostpool_and_its_enabled_children(self):
        config = {"global": {"environment": "test"}, "avd": {"hostpools": {
            "westeurope": {"pool-finance": {"enabled": True, "fslogix": {"enabled": True}}},
            "northeurope": {"pool-finance": {"enabled": False}},
        }}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "environments/test"
            path.mkdir(parents=True)
            (path / "config.yaml").write_text(yaml.safe_dump(config), encoding="ascii")
            self.assertEqual(resolve(Path(directory), "test", "04-avd", "westeurope", "pool-finance"), [
                '-target=azurerm_private_endpoint.fslogix["westeurope.pool-finance"]',
                '-target=module.fslogix["westeurope.pool-finance"]',
                '-target=module.hostpools["westeurope.pool-finance"]',
            ])
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                resolve(Path(directory), "test", "04-avd", "all", "pool-finance")
            with self.assertRaisesRegex(ValueError, "disabled"):
                resolve(Path(directory), "test", "04-avd", "northeurope", "pool-finance")

    def test_resolver_shell_emits_no_flags_for_full_stack_and_rejects_dormant_spoke(self):
        command = [os.environ.get("BASH", "bash"), "scripts/resolve-deploy-targets.sh", "--scope", "test", "--stack", "02-network"]
        full = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(full.stdout, "")
        target = subprocess.run(command + ["--region", "westeurope", "--component", "spoke-1"], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(target.returncode, 0)
        self.assertIn("disabled", target.stderr)

    def test_spoke_targets_include_only_the_selected_vnet_and_its_nsg_binding(self):
        fixture = load_config(ROOT / "tests/fixtures/network-security.yaml")
        fixture["network"]["spokes"]["westeurope"]["spoke-2"] = {"enabled": True}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "environments/test"
            path.mkdir(parents=True)
            (path / "network.yaml").write_text(yaml.safe_dump(fixture), encoding="ascii")
            targets = resolve(Path(directory), "test", "02-network", "westeurope", "spoke-1")
        self.assertEqual(targets, [
            '-target=module.spokes["westeurope.spoke-1"]',
            '-target=module.spokes["westeurope.spoke-1"].module.subnet_security.'
            'azurerm_subnet_network_security_group_association.this["westeurope.spoke-1.we-test-snet-endpoints"]',
        ])

    def test_gitlab_and_github_use_oidc_approval_and_state_scoped_locks(self):
        gitlab = load_config(ROOT / ".gitlab-ci.yml")
        self.assertEqual(gitlab["stages"], ["hygiene-and-validate", "preflight-readiness", "terraform-plan", "terraform-apply"])
        self.assertEqual(gitlab[".rollout"]["id_tokens"]["ARM_OIDC_TOKEN"]["aud"], "api://AzureADTokenExchange")
        self.assertEqual(gitlab[".rollout"]["resource_group"], "tfstate-${DEPLOY_SCOPE}-${DEPLOY_STACK}")
        self.assertEqual(gitlab["apply"]["rules"][0]["when"], "manual")
        self.assertFalse(gitlab["apply"]["rules"][0]["allow_failure"])
        self.assertTrue(gitlab["apply"]["needs"][0]["artifacts"])
        github = load_config(ROOT / ".github/workflows/deploy-rollout.yml")
        self.assertEqual(set(github["on"]["workflow_dispatch"]["inputs"]), {"scope", "stack", "region", "component", "action"})
        self.assertEqual(github["jobs"]["rollout"]["permissions"]["id-token"], "write")
        self.assertEqual(github["jobs"]["rollout"]["concurrency"]["group"], "tfstate-${{ inputs.scope }}-${{ inputs.stack }}")
