import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_collector_preflight as preflight
from environment_config import load_config


def fixture_id(number):
    return f"b6dd140e-86c5-4a86-b932-{number:012x}"


class CollectorPreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.approved = preflight.inventory()["targets"]

    def test_candidate_is_consistent_but_not_approved(self):
        self.assertEqual(preflight.inspect_candidate(), self.approved)
        with self.assertRaisesRegex(ValueError, "manifest differs"):
            preflight.approved_manifest()

    def test_candidate_tampering_is_rejected(self):
        manifest_path = preflight.ROOT / preflight.EVIDENCE / "azure-collection-manifest.json"
        inventory_path = preflight.ROOT / preflight.EVIDENCE / "state-target-inventory.json"
        manifest = preflight.json_file(manifest_path)
        baseline = preflight.json_file(inventory_path)
        for field in ("manifest", "inventory"):
            altered_manifest = json.loads(json.dumps(manifest))
            altered_baseline = json.loads(json.dumps(baseline))
            (altered_manifest if field == "manifest" else altered_baseline)["targets"][0]["backend"]["key"] = "tampered"
            with self.subTest(field=field), patch.object(preflight, "json_file", side_effect=[altered_manifest, altered_baseline]):
                with self.assertRaisesRegex(ValueError, "Invalid or modified"):
                    preflight.inspect_candidate()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        values = folder / "values"
        values.mkdir()
        export = folder / "exports"
        export.mkdir()
        self.config = {
            "collection_id": "SYNTHETIC-LOCAL",
            "subscriptions": {"test": fixture_id(11), "prod": fixture_id(12)},
            "values_directory": str(values),
            "export_directory": str(export),
            "collector": {"tenant_id": fixture_id(1), "object_id": fixture_id(2)},
            "management_root_group_id": fixture_id(1),
            "identities": {},
        }
        self.documents = {}
        for number, scope in enumerate(preflight.SCOPES, 10):
            (values / f"{scope}.yaml").write_text("synthetic", encoding="ascii")
            self.documents[scope] = load_config(preflight.ROOT / "scopes" / scope)
            self.documents[scope]["global"].update(
                tenant_id=fixture_id(1), subscription_id=fixture_id(number),
                state_backend={"resource_group_name": "rg-fixture", "storage_account_name": f"synthetic{number}",
                               "container_name": "tfstate"},
            )
        self.documents["test"]["platform_ops"]["github_vmss_runners"]["enabled"] = True
        refs = {}
        for target in self.approved:
            mapping = {}
            for role, reference in target["identity_references"].items():
                if role in preflight.CLIENT_ROLES and reference:
                    number = refs.setdefault(reference, len(refs) + 100)
                    mapping[role] = {"client_id": fixture_id(number), "object_id": fixture_id(number + 100)}
            mapping["RECOVERY"] = {"object_id": fixture_id(300)}
            mapping["UNLOCK"] = {"object_id": fixture_id(301)}
            self.config["identities"][target["id"]] = mapping

    def validate(self):
        def document(_, scope, **kwargs):
            self.assertTrue(kwargs["require_values"])
            return self.documents[scope]
        with patch.object(preflight, "load_scope", side_effect=document), patch.object(
                preflight, "inspect_contract", return_value=self.approved):
            return preflight.prepare(self.config)

    def test_validated_fixture_preserves_keys_and_resolves_active_dependency(self):
        result = self.validate()
        self.assertEqual([t["backend"]["key"] for t in result["targets"]],
                         [t["backend"]["key"] for t in self.approved])
        platform = next(t for t in result["targets"] if t["id"] == "test/platform")
        self.assertEqual(platform["dependencies"], [])

    def test_test_only_requires_exact_five_bindings_without_prod(self):
        self.config["phase"] = "test"
        self.config["subscriptions"] = {"test": self.config["subscriptions"]["test"]}
        self.config["identities"] = {key: value for key, value in self.config["identities"].items()
                                     if key.startswith("test/")}
        result = self.validate()
        self.assertEqual([item["id"] for item in result["targets"]],
                         [item["id"] for item in self.approved if item["scope"] == "test"])
        self.assertEqual(len(result["targets"]), 5)
        self.assertEqual(set(result["subscriptions"]), {"test"})
        del self.config["identities"]["test/network"]
        with self.assertRaises(preflight.MissingInput):
            self.validate()

    def test_confirmed_subscription_and_storage_coordinates_for_all_thirteen_bindings(self):
        result = self.validate()
        self.assertEqual(result["subscriptions"], self.config["subscriptions"])
        storage_counts = {"test": 0, "prod": 0}
        for target, approved in zip(result["targets"], self.approved, strict=True):
            scope = approved["storage_scope"]
            storage_counts[scope] += 1
            state = self.documents[scope]["global"]
            self.assertEqual(target["id"], approved["id"])
            self.assertEqual(target["identity_references"], approved["identity_references"])
            self.assertEqual(target["backend"], {
                **state["state_backend"], "subscription_id": self.config["subscriptions"][scope],
                "key": approved["backend"]["key"],
            })
        self.assertEqual(storage_counts, {"test": 5, "prod": 8})
        registry_counts = {
            scope: sum(target["scope"] == scope for target in result["targets"])
            for scope in ("tenant", "test", "prod")
        }
        self.assertEqual(registry_counts, {"tenant": 3, "test": 5, "prod": 5})

    def test_reversed_scope_files_are_rejected_against_independent_assignment(self):
        test, prod = (self.documents[scope]["global"] for scope in ("test", "prod"))
        test["subscription_id"], prod["subscription_id"] = prod["subscription_id"], test["subscription_id"]
        with self.assertRaisesRegex(preflight.SubscriptionConflict, "reverse"):
            self.validate()

    def test_matching_subscriptions_do_not_allow_a_wrong_tenant(self):
        self.documents["test"]["global"]["tenant_id"] = fixture_id(80)
        with self.assertRaisesRegex(ValueError, "test: tenant differs"):
            self.validate()

    def test_tenant_root_group_matches_the_tenant_uuid_case_insensitively(self):
        self.config["management_root_group_id"] = fixture_id(1).upper()
        self.assertEqual(self.validate()["management_root_group_id"], fixture_id(1))

    def test_child_groups_and_a_different_tenant_root_are_rejected(self):
        for group in ("platform", "platform-operations", "landing-zones", fixture_id(80)):
            with self.subTest(group=group):
                self.config["management_root_group_id"] = group
                with self.assertRaisesRegex(ValueError, "management_root_group_id"):
                    self.validate()

    def test_missing_approved_subscription_is_rejected(self):
        del self.config["subscriptions"]["test"]
        with self.assertRaisesRegex(preflight.MissingInput, "subscriptions"):
            self.validate()

    def test_missing_scope_subscription_is_rejected(self):
        del self.documents["test"]["global"]["subscription_id"]
        with self.assertRaisesRegex(preflight.MissingInput, "test.global.subscription_id"):
            self.validate()

    def test_duplicate_or_conflicting_subscription_assignments_are_rejected(self):
        test = self.config["subscriptions"]["test"]
        prod = self.config["subscriptions"]["prod"]
        self.config["subscriptions"]["prod"] = test
        with self.assertRaisesRegex(preflight.SubscriptionConflict, "distinct"):
            self.validate()
        self.config["subscriptions"]["prod"] = prod
        self.documents["prod"]["global"]["subscription_id"] = test
        with self.assertRaisesRegex(preflight.SubscriptionConflict, "same subscription"):
            self.validate()
        self.documents["prod"]["global"]["subscription_id"] = fixture_id(80)
        with self.assertRaisesRegex(preflight.SubscriptionConflict, "prod.global.subscription_id"):
            self.validate()
        self.documents["prod"]["global"]["subscription_id"] = prod
        self.documents["prod"]["global"]["state_backend"]["storage_account_name"] = (
            self.documents["test"]["global"]["state_backend"]["storage_account_name"]
        )
        with self.assertRaisesRegex(preflight.SubscriptionConflict, "distinct Storage Accounts"):
            self.validate()

    def test_optional_privileged_mappings_do_not_block_initial_preflight(self):
        for mapping in self.config["identities"].values():
            for role in preflight.PRIVILEGED_ROLES:
                mapping.pop(role, None)
        self.assertEqual(len(self.validate()["targets"]), 13)
        self.config["collector"].pop("object_id")
        with self.assertRaises(preflight.MissingInput):
            self.validate()

    def test_self_resolution_uses_local_files_and_scoped_approved_environment(self):
        environment = {
            "APPROVED_VALUES_DIRECTORY": self.config["values_directory"],
            "APPROVED_COLLECTION_ID": self.config["collection_id"],
            "APPROVED_TEST_SUBSCRIPTION_ID": self.config["subscriptions"]["test"],
            "APPROVED_PROD_SUBSCRIPTION_ID": self.config["subscriptions"]["prod"],
            "APPROVED_MANAGEMENT_ROOT_GROUP_ID": self.config["management_root_group_id"],
            "PROTECTED_EVIDENCE_DIRECTORY": self.config["export_directory"],
            "APPROVED_COLLECTOR_TENANT_ID": self.config["collector"]["tenant_id"],
            "APPROVED_COLLECTOR_OBJECT_ID": self.config["collector"]["object_id"],
        }
        for target in self.approved:
            for role in preflight.ROUTINE_ROLES:
                name, field = target["identity_references"][role].split("/")
                key = f"APPROVED_{name.upper().replace('-', '_')}_{field}"
                identity = self.config["identities"][target["id"]][role]
                environment[key] = identity["client_id"]
                environment[key + "_OBJECT_ID"] = identity["object_id"]
        self.config = preflight.resolve_local(self.approved, env=environment)
        self.assertEqual(len(self.validate()["targets"]), 13)
        environment.pop("APPROVED_COLLECTOR_OBJECT_ID")
        with self.assertRaisesRegex(preflight.MissingInput, "APPROVED_COLLECTOR_OBJECT_ID"):
            preflight.resolve_local(self.approved, env=environment)

    def test_missing_input_and_binding_fail_closed(self):
        path = self.config.pop("export_directory")
        with self.assertRaises(preflight.MissingInput):
            self.validate()
        self.config["export_directory"] = path
        self.config["identities"].pop("prod/network")
        with self.assertRaises(preflight.MissingInput):
            self.validate()

    def test_missing_values_file_is_not_replaced_with_example(self):
        with TemporaryDirectory() as directory:
            self.config["values_directory"] = directory
            shutil.copyfile(preflight.ROOT / "values/test.example.yaml", Path(directory) / "test.example.yaml")
            with self.assertRaises(preflight.MissingInput):
                self.validate()

    def test_example_and_malformed_values_rejected(self):
        valid = self.config["collector"]["tenant_id"]
        for value in ("12345678-1234-1234-1234-123456789abc", "11111111-1111-1111-1111-111111111111", "__TENANT_ID__", "invalid"):
            with self.subTest(value=value):
                self.config["collector"]["tenant_id"] = value
                with self.assertRaisesRegex(ValueError, "malformed or example"):
                    self.validate()
        self.config["collector"]["tenant_id"] = valid
        self.documents["test"]["global"]["state_backend"]["storage_account_name"] = "sttesttfstate01"
        with self.assertRaisesRegex(ValueError, "example Storage Account"):
            self.validate()
        shutil.copyfile(preflight.ROOT / "values/test.example.yaml",
                        Path(self.config["values_directory"]) / "test.yaml")
        with self.assertRaises(ValueError):
            preflight.load_scope(preflight.ROOT, "test", values_file=Path(self.config["values_directory"]) / "test.yaml",
                                 require_values=True)

    def test_conflicting_tenant_and_workflow_identity_are_rejected(self):
        self.documents["prod"]["global"]["tenant_id"] = fixture_id(1000)
        with self.assertRaisesRegex(ValueError, "collector tenant"):
            self.validate()
        self.documents["prod"]["global"]["tenant_id"] = fixture_id(1)
        self.config["identities"]["test/platform"]["PLAN"] = {
            "client_id": fixture_id(1001), "object_id": fixture_id(1002),
        }
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.validate()

    def test_collector_cannot_share_identity_or_export_into_git(self):
        self.config["export_directory"] = str(preflight.ROOT)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.validate()
        self.config["export_directory"] = str(Path(self.config["values_directory"]).parent / "exports")
        self.config["collector"]["object_id"] = fixture_id(300)
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.validate()

    def test_no_config_or_manifest_operation_injection(self):
        self.config["operations"] = []
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.validate()
        manifest_path = preflight.ROOT / preflight.EVIDENCE / "azure-collection-manifest.json"
        for update in ({"method": "POST"}, {"uri_template": "https://graph.microsoft.com/v1.0/users"}):
            with self.subTest(update=update):
                manifest = json.loads(manifest_path.read_bytes())
                self.assertEqual(len(manifest["operations"]), 36)
                manifest["operations"][0].update(update)
                with patch.object(preflight, "json_file", return_value=manifest):
                    with self.assertRaisesRegex(ValueError, "manifest differs"):
                        preflight.inspect_contract()


if __name__ == "__main__":
    unittest.main()
