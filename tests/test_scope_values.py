from hashlib import sha256
from pathlib import Path
import shutil
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from environment_config import load_config
from scope_values import inventory, load_scope, load_values, security_gate
from deployment_contract import environment_registry

SCOPES = tuple(environment_registry()["bindings"])


class ScopeValuesTest(unittest.TestCase):
    def test_domain_merge_preserves_strict_fragment_validation(self):
        from environment_config import merge
        target = {"nested": {"enabled": True}}
        merge(target, {"nested": {"enabled": True, "count": 2}}, "test", allow_identical=True)
        self.assertEqual(target, {"nested": {"enabled": True, "count": 2}})
        with self.assertRaisesRegex(ValueError, "Conflicting domain configuration at nested.enabled"):
            merge(target, {"nested": {"enabled": 1}}, "test", allow_identical=True)
        with self.assertRaisesRegex(ValueError, "duplicate configuration path nested.enabled"):
            merge(target, {"nested": {"enabled": True}}, "test")

    def test_runner_files_resolve_as_independent_instances(self):
        from environment_config import load_fragments
        with TemporaryDirectory() as folder:
            base = Path(folder) / "runners"
            paths = [base / region / instance / "runner.yaml" for region, instance in
                     (("we", "runner-01"), ("ne", "runner-02"))]
            for path, enabled in zip(paths, (True, False), strict=True):
                path.parent.mkdir(parents=True)
                path.write_text(yaml.safe_dump({"platform_ops": {"github_vmss_runners": {
                    "enabled": enabled, "max_instances": 3 if enabled else 7}}}), encoding="ascii")
            config = load_fragments(paths, sources={}, runner_instances=True)
            runners = config["platform_ops"]["github_vmss_runners"]
            self.assertEqual(set(runners), {"we/runner-01", "ne/runner-02"})
            self.assertEqual(runners["we/runner-01"]["max_instances"], 3)
            self.assertEqual(runners["ne/runner-02"]["max_instances"], 7)

    def test_dependency_order_rejects_cycles_and_unknown_domains(self):
        from deployment_contract import deployment_order, environment_registry
        graph = environment_registry()["dependencies"]
        order = deployment_order(graph)
        for domain, dependencies in graph.items():
            for dependency in dependencies:
                self.assertLess(order.index(dependency), order.index(domain))
        with self.assertRaisesRegex(ValueError, "Cyclic"):
            deployment_order(dict(graph, identity=["security"]))
        with self.assertRaisesRegex(ValueError, "Invalid domain dependency"):
            deployment_order(dict(graph, identity=["unknown"]))

    def test_registry_rejects_noncanonical_scope_bindings(self):
        from deployment_contract import environment_registry
        registry = environment_registry()
        registry["scopes"]["qa"] = dict(registry["scopes"]["test"],
            state_prefix="greenfield/qa", values_scope="qa", configuration_scope="qa",
            identity_prefix="gh-oidc-cicd-foundation-qa", github_rg_provisioner_environment="qa-rg-provisioner",
            github_plan_environment="qa", github_apply_environment="qa")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "scopes" / "qa").mkdir(parents=True)
            registry_file = root / "scopes" / "registry.yml"
            registry_file.write_text(yaml.safe_dump(registry), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "invalid baseline bindings"):
                environment_registry(registry_file)

    def test_inventory_and_source_immutability(self):
        files = sorted((ROOT / "scopes").rglob("*.yaml"))
        self.assertGreaterEqual(len(files), 100)
        snapshot = {file: sha256(file.read_bytes()).digest() for file in files}
        changes = subprocess.check_output(
            ["git", "diff", "HEAD", "--", "scopes"], cwd=ROOT,
        )
        markdown = (ROOT / "docs/placeholder-inventory.md").read_text(encoding="ascii")
        for scope in SCOPES:
            with self.subTest(scope=scope):
                expected = inventory(load_config(ROOT / "scopes" / scope))
                self.assertGreater(len(expected), 0)
                documented = set(re.findall(
                    rf"^\| `([^\x60]+)` \| `scopes/{scope}/", markdown, re.M,
                ))
                self.assertEqual(documented, expected)
                example = ROOT / "values" / f"{scope}.example.yaml"
                values = load_values(example, scope, expected)
                self.assertTrue(all(value == "" for value in values.values()))
                with self.assertRaisesRegex(ValueError, "target domain"):
                    load_scope(ROOT, scope, example)
        self.assertEqual(snapshot, {file: sha256(file.read_bytes()).digest() for file in files})
        self.assertEqual(subprocess.check_output(
            ["git", "diff", "HEAD", "--", "scopes"], cwd=ROOT,
        ), changes)

    def test_values_files_are_ignored_and_untracked(self):
        names = subprocess.check_output(
            ["git", "ls-files", "values/"], cwd=ROOT, text=True,
        ).splitlines()
        self.assertEqual(set(names), {"values/README.md", *(
            f"values/{scope}.example.yaml" for scope in SCOPES
        )})
        for scope in SCOPES:
            subprocess.run(["git", "check-ignore", "-q", f"values/{scope}.yaml"], cwd=ROOT, check=True)
        security_gate(ROOT)

    def test_gate_reads_index_and_working_tree_without_echoing_identifiers(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", directory], check=True)
            path = root / "configuration.yaml"
            path.write_text("tenant_id: __TENANT_ID__\n", encoding="ascii")
            subprocess.run(["git", "add", path.name], cwd=root, check=True)
            identifier = "01234567-0123-0123-0123-0123456789ab"
            path.write_text(f"tenant_id: {identifier}\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "configuration.yaml: literal") as first:
                security_gate(root)
            self.assertNotIn(identifier, str(first.exception))
            subprocess.run(["git", "add", path.name], cwd=root, check=True)
            path.write_text("tenant_id: __TENANT_ID__\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "configuration.yaml: literal"):
                security_gate(root)
            values = root / "values" / "test.yaml"
            values.parent.mkdir()
            values.touch()
            subprocess.run(["git", "add", values.relative_to(root)], cwd=root, check=True)
            with self.assertRaisesRegex(ValueError, "operator values file is tracked"):
                security_gate(root)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.templates = self.root / "scopes" / "test"
        self.templates.mkdir(parents=True)
        shutil.copyfile(ROOT / "scopes/registry.yml", self.root / "scopes/registry.yml")
        (self.root / "scopes" / "global.yaml").write_text(
            "tenant: {naming_standards: {region_short_codes: {westeurope: we}}}\n", encoding="ascii",
        )
        (self.templates / "env.yaml").write_text("global: {environment: test}\n", encoding="ascii")
        self.templates = self.templates / "network"
        self.templates.mkdir()
        self.source = self.templates / "01.yaml"
        self.source.write_text(
            "resource: {enabled: true, count: __TEST_COUNT__, audit: __TEST_AUDIT__}\n",
            encoding="ascii",
        )
        (self.templates / "02.yaml").write_text(
            "resource: {label: __TEST_LABEL__}\n"
            "dormant: {enabled: false, label: prefix-__TEST_LABEL__}\n",
            encoding="ascii",
        )
        self.file = self.root / "file.yaml"
        self.document = {
            "schema_version": 1, "scope": "test",
            "values": {"__TEST_COUNT__": 3, "__TEST_AUDIT__": False, "__TEST_LABEL__": "sample"},
        }

    def resolve(self):
        self.file.write_text(yaml.safe_dump(self.document), encoding="ascii")
        return load_scope(self.root, "test", self.file, domain="network")

    def test_post_merge_scalar_types_and_whole_token_matching(self):
        first = self.resolve()
        self.assertEqual(first, self.resolve())
        self.assertIs(type(first["resource"]["count"]), int)
        self.assertIs(first["resource"]["audit"], False)
        self.assertEqual(first["resource"]["label"], "sample")
        self.assertEqual(first["dormant"]["label"], "prefix-__TEST_LABEL__")

    def test_cross_scope_key_wrong_header_unknown_and_empty_input(self):
        self.document["scope"] = "prod"
        with self.assertRaisesRegex(ValueError, "invalid schema_version, scope"):
            self.resolve()
        self.document["scope"] = "test"
        for unexpected in ("__PROD_COUNT__", "invalid"):
            self.document["values"][unexpected] = 5
            with self.assertRaisesRegex(ValueError, "unknown or cross-scope"):
                self.resolve()
            del self.document["values"][unexpected]
        self.document["values"]["__TEST_OTHER_DOMAIN__"] = "sample"
        self.assertEqual(self.resolve()["resource"]["label"], "sample")
        del self.document["values"]["__TEST_OTHER_DOMAIN__"]
        self.document["values"]["__TEST_LABEL__"] = ""
        with self.assertRaisesRegex(ValueError, r"test .*02\.yaml resource\.label: unresolved"):
            self.resolve()
        del self.document["values"]["__TEST_LABEL__"]
        with self.assertRaisesRegex(ValueError, r"test .*02\.yaml resource\.label: missing"):
            self.resolve()

    def test_duplicate_yaml_and_duplicate_merged_leaf(self):
        self.file.write_text(yaml.safe_dump(self.document) + "  __TEST_LABEL__: other\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "invalid YAML or duplicate key"):
            load_scope(self.root, "test", self.file, domain="network")
        self.file.unlink()
        extra = self.templates / "03.yaml"
        extra.write_text("resource: {count: 5}\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, r"03\.yaml: duplicate configuration path resource\.count"):
            load_scope(self.root, "test", self.file, domain="network")
        extra.write_text("resource: {count: 5, count: 6}\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "duplicate YAML key"):
            load_scope(self.root, "test", self.file, domain="network")

    def test_partial_active_token_and_secret_material_fail(self):
        path = self.templates / "02.yaml"
        original = path.read_text(encoding="ascii")
        path.write_text(original.replace("label: __TEST_LABEL__", "label: prefix-__TEST_LABEL__"), encoding="ascii")
        with self.assertRaisesRegex(ValueError, r"02\.yaml resource\.label: unresolved"):
            self.resolve()
        path.write_text(original, encoding="ascii")
        material = "-----BEGIN PRIVATE KEY-----"
        self.document["values"]["__TEST_LABEL__"] = material
        with self.assertRaisesRegex(ValueError, r"values\.__TEST_LABEL__") as error:
            self.resolve()
        self.assertNotIn(material, str(error.exception))

    def test_file_variable_precedence_and_no_fallback(self):
        self.resolve()
        with patch.dict("os.environ", {"CONFIG_VALUES_TEST_FILE": str(self.file)}):
            self.assertEqual(load_scope(self.root, "test", domain="network")["resource"]["label"], "sample")
        with patch.dict("os.environ", {"CONFIG_VALUES_TEST_FILE": "", "CONFIG_VALUES_PROD_FILE": str(self.file)}):
            self.assertEqual(load_scope(self.root, "test", domain="network")["resource"]["label"], "__TEST_LABEL__")
            with self.assertRaisesRegex(ValueError, "required values file is missing"):
                load_scope(self.root, "test", require_values=True, domain="network")

    def test_domain_isolation_and_empty_subdirectory(self):
        adjacent = self.templates.parent / "services"
        adjacent.mkdir()
        (adjacent / "network.yaml").write_text("resource: {count: 99}\n", encoding="ascii")
        self.assertEqual(self.resolve()["resource"]["count"], 3)
        (self.templates / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "empty target-domain subdirectory"):
            self.resolve()

    def test_registered_empty_branch_rejects_populated_yaml(self):
        branch = self.templates / "spokes" / "app-workloads-avd" / "we"
        branch.mkdir(parents=True)
        self.assertEqual(self.resolve()["resource"]["count"], 3)
        (branch / "unexpected.yaml").write_text("item: true\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "permitted empty branch contains files"):
            self.resolve()

    def test_duplicate_paths_in_domain_fail_closed(self):
        nested = self.templates / "nested"
        nested.mkdir()
        (nested / "security.yaml").write_text("resource: {count: 4}\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "duplicate configuration path resource.count"):
            self.resolve()

    def test_domain_name_is_not_a_file_name_selector(self):
        tenant = self.root / "scopes" / "tenant"
        (tenant / "endpoint").mkdir(parents=True)
        (tenant / "security").mkdir()
        (tenant / "env.yaml").write_text("global: {environment: tenant}\n", encoding="ascii")
        (tenant / "endpoint" / "security.yaml").write_text("chosen: endpoint\n", encoding="ascii")
        (tenant / "security" / "endpoint.yaml").write_text("chosen: security\n", encoding="ascii")
        self.assertEqual(load_scope(self.root, "tenant", domain="endpoint")["chosen"], "endpoint")
        self.assertEqual(load_scope(self.root, "tenant", domain="security")["chosen"], "security")
