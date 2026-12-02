from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from scripts.environment_config import load_config


ROOT = Path(__file__).resolve().parents[2]
GERMAN_VOCABULARY = re.compile(
    r"\b(?:un[d]|ode[r]|nic[h]t|fue[r]|mus[s]|wir[d]|werde[n]|wurd[e]|"
    r"ei[n][emnr]?|dies[e][rn]?|ih[r]e|be[i]m|bitt[e]|au[c]h|"
    r"si[n]d|is[t]|nu[r]|mi[t]|be[i]|vo[n]|al[s]|na[c]h|vo[r]|ohn[e]|uebe[r]|"
    r"zu[r]|zu[m]|au[f]|au[s]|da[s]|de[mn]|da[s]s|wie[d]er|wen[n][s]?|"
    r"beispie[l]|anleitun[g]|einrichtun[g]|bereitstellun[g]|sicherhei[t]|"
    r"berechtigunge[n]|berechtigun[g]|verwaltun[g]|einstellunge[n]|"
    r"zentral[e][s]?|vorlag[e]|hinwei[s]|abschnit[t]|fehlermeldun[g]|"
    r"schluesse[l]|beschreibun[g]|ausfuehre[n]|anforderun[g]|abweichun[g]|"
    r"koste[n]|bestehen[d]|verfuegba[r]|erstell[e]n|pruefe[n]|aenderun[g])\b",
    re.IGNORECASE | re.ASCII,
)
ENCODING_ARTIFACT = re.compile(r"(?<=\d)\?(?=\d)")
RETIRED_REFERENCES = re.compile(
    r"ena[4]|\bCAF\s+Rove[r]\b|\b10\.(?:20|40|50)\.\d{1,3}\.\d{1,3}\b|"
    r"__PROD_[A-Z0-9_]+_IMAGE_DEFINITION_ID__", re.IGNORECASE | re.ASCII,
)


class RepositoryHygieneTest(unittest.TestCase):
    def test_repository_english_ascii_hygiene(self):
        entries = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
        ).decode("utf-8").split("\0")
        problems = []
        for entry in sorted(set(entries) - {""}):
            path = ROOT / entry
            if not path.is_file():
                continue
            if not entry.isascii() or GERMAN_VOCABULARY.search(entry) or RETIRED_REFERENCES.search(entry):
                problems.append(f"{entry}: language or encoding match in path")
            for number, line in enumerate(path.read_bytes().splitlines(), 1):
                try:
                    text = line.decode("ascii")
                except UnicodeDecodeError as exc:
                    problems.append(f"{entry}:{number}: non-ASCII byte 0x{line[exc.start]:02x}")
                    continue
                match = GERMAN_VOCABULARY.search(text) or ENCODING_ARTIFACT.search(text) or RETIRED_REFERENCES.search(text)
                if match:
                    problems.append(f"{entry}:{number}: language or encoding match {match[0]!r}")
        self.assertFalse(problems, "\n".join(problems))


class EnvironmentTreeTest(unittest.TestCase):
    def test_recursive_tree_loads_all_environment_domains(self):
        tenant = load_config(ROOT / "environments/tenant")
        self.assertIn("hybrid_identity", tenant["stacks"]["tenant_identity_sec"]["identity"])
        self.assertEqual(len(tenant["stacks"]["tenant_intune_mgmt"]["host_configuration"]["profiles"]), 8)
        scopes = [ROOT / "environments" / scope for scope in ("test", "prod")]
        expected = {
            "00-global.yaml", "02-network/network.yaml", "02-network/egress-profiles.yaml",
            "03-platform/00-logging-monitoring.yaml", "03-platform/01-governance-guardrails.yaml",
            "03-platform/runners/we/runner-01/00-runner.yaml",
            "03-platform/shared-images/00-compute-gallery.yaml", "03-platform/shared-images/definitions/01-win11-avd-26h2.yaml",
            "03-platform/compute-vms/domain-controllers/we/dc-01/00-vm.yaml",
            "03-platform/compute-vms/management-hosts/we/mgmt-01/00-vm.yaml",
            "03-platform/ai-services/00-ai-foundations.yaml", "03-platform/ai-services/we/openai-01/00-openai.yaml",
            "03-platform/ai-services/we/search-01/00-search.yaml", "03-platform/ai-services/we/private-endpoints/00-pe.yaml",
            "04-avd/00-avd-global.yaml", "05-w365/00-w365-global.yaml", "05-w365/01-network-connections.yaml",
            "05-w365/policies/policy-standard-01.yaml", "05-w365/policies/policy-privileged-01.yaml",
        }
        for region in ("we", "ne"):
            expected.update(f"02-network/hubs/{region}/{name}.yaml"
                            for name in ("00-vnet", "01-nsg", "02-routing", "03-edge"))
            for role in ("01-identity-shared-services", "02-app-workloads-avd"):
                expected.update(f"02-network/spokes/{role}/{region}/vnet-01/{name}.yaml"
                                for name in ("00-vnet", "01-nsg", "02-routing"))
            expected.update(f"04-avd/{region}/hp-01/{name}.yaml"
                            for name in ("00-hostpool", "01-session-hosts", "02-appgroups-workspace", "03-fslogix"))
        for scope in scopes:
            with self.subTest(scope=scope.name):
                scope_files = expected | ({"03-platform/compute-vms/domain-controllers/we/dc-02/00-vm.yaml"} if scope.name == "prod" else set())
                if scope.name == "prod":
                    scope_files = (scope_files - {"03-platform/shared-images/definitions/01-win11-avd-26h2.yaml"}) | {
                        "03-platform/shared-images/definitions/01-win11-avd.yaml",
                        "03-platform/shared-images/definitions/02-github-runner-ubuntu.yaml",
                    }
                self.assertEqual({path.relative_to(scope).as_posix() for path in scope.rglob("*.yaml")}, scope_files)
                network = load_config(scope / "02-network")["network"]
                self.assertTrue({"virtual_machines", "domain_controllers", "management_hosts"}.isdisjoint(network))
                ops = load_config(scope / "03-platform")["platform_ops"]
                self.assertIn("ai", ops)
                self.assertNotIn("ena" + "4", repr(ops).lower())
                config = load_config(scope)
                self.assertEqual(set(config), {
                    "global", "network", "platform_ops", "compute_gallery", "compute_vms", "avd", "w365",
                } | ({"image_definitions"} if scope.name == "prod" else set()))
                self.assertEqual(config["global"]["region_short_codes"],
                                 {"westeurope": "we", "northeurope": "ne", "germanywestcentral": "gwc"})
                hub = config["network"]["hubs"]["westeurope"]["hub-1"]
                self.assertTrue({"subnets", "route_tables", "azure_firewall", "nat_gateway"} <= hub.keys())
                for region, code, base in zip(
                    ("westeurope", "northeurope"), ("we", "ne"),
                    (10, 100), strict=True,
                ):
                    hub = network["hubs"][region]["hub-1"]
                    spoke = network["spokes"][region]["spoke-1"]
                    subnet = f"{code}-{scope.name}-snet"
                    base_ip = f"10.{base}"
                    self.assertEqual(hub["address_space"], [f"{base_ip}.0.0/23"])
                    self.assertEqual(hub["vpn_gateway"]["subnet_prefix"], f"{base_ip}.0.0/27")
                    self.assertEqual(hub["azure_firewall"]["subnet_prefix"], f"{base_ip}.0.192/26")
                    self.assertEqual(hub["nva"]["subnet_prefix"], f"{base_ip}.0.160/27")
                    for name, cidr in (("AzureBastionSubnet", "1.192/26"),
                                       (f"{subnet}-shared", "1.0/25")):
                        self.assertEqual(hub["subnets"][name]["address_prefixes"], [f"{base_ip}.{cidr}"])
                    self.assertEqual(spoke["address_space"], [f"{base_ip}.2.0/24"])
                    self.assertEqual(network["spokes"][region]["spoke-2"]["address_space"], [f"{base_ip}.4.0/24"])
                    ranges = [("identity", "0/27"), ("frontend", "32/27"), ("applayer", "96/27"), ("backend", "128/27"), ("storage-pe", "224/27"), ("endpoints", "160/27"), ("runners", "192/27")]
                    if code == "we":
                        ranges.append(("functions", "64/27"))
                    for name, cidr in ranges:
                        prefixes = spoke["subnets"][f"{subnet}-{name}"]["address_prefixes"]
                        self.assertEqual(prefixes, [f"{base_ip}.2.{cidr}"])

    def test_duplicate_leaves_and_mapping_conflicts_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "nested"
            nested.mkdir()
            (root / "00.yaml").write_text("scope: {service: {enabled: false}}\n", encoding="ascii")
            for fragment in ("scope: {service: {enabled: false}}", "scope: {service: []}"):
                with self.subTest(fragment=fragment):
                    (nested / "01.yaml").write_text(fragment, encoding="ascii")
                    with self.assertRaisesRegex(ValueError, r"duplicate configuration path scope\.service"):
                        load_config(root)
            (nested / "01.yaml").write_text("settings: {mode: on, mode: off}", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "duplicate YAML key"):
                load_config(root)

    def test_existing_state_boundaries(self):
        expected = {
            "00-tenant": "00-tenant-identity-sec.tfstate",
            "01-intune": "01-tenant-intune-mgmt.tfstate",
            "02-network": "greenfield/network.tfstate",
            "03-platform": "greenfield/platform-ops.tfstate",
            "04-avd": "greenfield/avd.tfstate",
            "05-w365": "greenfield/w365.tfstate",
        }
        actual = {}
        for path in (ROOT / "stacks").glob("*/*.tf"):
            backend = re.search(r'backend "azurerm" \{[^}]*?\bkey\s*=\s*"([^"]+)"', path.read_text("ascii"), re.S)
            if backend:
                self.assertNotIn(path.parent.name, actual)
                actual[path.parent.name] = backend[1]
        self.assertEqual(actual, expected)
