from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scope_values import load_scope, resolve_greenfield_backend
from deployment_contract import STACKS, binding


class GreenfieldBackendResolutionTests(unittest.TestCase):
    def test_deterministic_and_distinct_backend_coordinates(self):
        def values(scope, subscription):
            prefix = scope.upper()
            return {"__COMPANY_CODE__": "examplecompany", f"__{prefix}_SUBSCRIPTION_ID__": subscription,
                    f"__{prefix}_STATE_RG_NAME__": "", f"__{prefix}_STATE_STORAGE_ACCOUNT__": "",
                    f"__{prefix}_STATE_CONTAINER_NAME__": ""}
        test = values("test", "00000000-0000-0000-0000-000000000001")
        prod = values("prod", "00000000-0000-0000-0000-000000000002")
        test_result = resolve_greenfield_backend("test", test)
        prod_result = resolve_greenfield_backend("prod", prod)
        self.assertEqual(test_result, resolve_greenfield_backend("test", test))
        self.assertNotEqual(test_result["__TEST_STATE_STORAGE_ACCOUNT__"], prod_result["__PROD_STATE_STORAGE_ACCOUNT__"])
        self.assertLessEqual(len(test_result["__TEST_STATE_STORAGE_ACCOUNT__"]), 24)
        self.assertEqual(test_result["__TEST_STATE_CONTAINER_NAME__"], "tfstate")
        self.assertEqual([binding("tenant", stack)[0] for stack in STACKS[:3]], ["prod"] * 3)
        self.assertEqual(len([binding(scope, stack) for scope in ("test", "prod") for stack in STACKS[3:]]) + 3, 13)

    def test_partial_coordinates_fail_closed(self):
        data = {"__TEST_STATE_RG_NAME__": "existing-rg", "__TEST_STATE_STORAGE_ACCOUNT__": "", "__TEST_STATE_CONTAINER_NAME__": ""}
        with self.assertRaisesRegex(ValueError, "entirely"):
            resolve_greenfield_backend("test", data)

    def test_scope_loader_supplies_generated_values(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            templates = root / "scopes" / "test"
            templates.mkdir(parents=True)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "scopes/registry.yml", root / "scopes/registry.yml")
            (root / "scopes/global.yaml").write_text("{}\n", encoding="ascii")
            (templates / "network").mkdir()
            (templates / "network/network.yaml").write_text("network: {}\n", encoding="ascii")
            (templates / "env.yaml").write_text("global:\n  environment: test\n  tenant_id: __TENANT_ID__\n  company_code: __COMPANY_CODE__\n  subscription_id: __TEST_SUBSCRIPTION_ID__\n  state_backend:\n    resource_group_name: __TEST_STATE_RG_NAME__\n    storage_account_name: __TEST_STATE_STORAGE_ACCOUNT__\n    container_name: __TEST_STATE_CONTAINER_NAME__\n", encoding="ascii")
            values = {"__TENANT_ID__": "00000000-0000-0000-0000-000000000001", "__COMPANY_CODE__": "example", "__TEST_SUBSCRIPTION_ID__": "00000000-0000-0000-0000-000000000002", "__TEST_STATE_RG_NAME__": "", "__TEST_STATE_STORAGE_ACCOUNT__": "", "__TEST_STATE_CONTAINER_NAME__": ""}
            values_path = root / "test.yaml"
            values_path.write_text(yaml.safe_dump({"schema_version": 1, "scope": "test", "values": values}), encoding="ascii")
            backend = load_scope(root, "test", values_path, require_values=True, domain="network")["global"]["state_backend"]
            self.assertEqual(backend["container_name"], "tfstate")
            self.assertTrue(backend["storage_account_name"].startswith("stexampletest"))


if __name__ == "__main__":
    unittest.main()
