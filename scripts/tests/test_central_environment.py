import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import hcl2
import yaml


ROOT = Path(__file__).resolve().parents[2]
BASH = os.environ.get("BASH", "bash")


class CentralEnvironmentTest(unittest.TestCase):
    def test_backend_generator_uses_central_scope_and_tenant_uses_prod(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "scripts").mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            generator = root / "scripts/generate-backend-config.sh"
            shutil.copyfile(ROOT / "scripts/generate-backend-config.sh", generator)
            for filename in ("scope_values.py", "environment_config.py", "deployment_contract.py"):
                shutil.copyfile(ROOT / "scripts" / filename, root / "scripts" / filename)
            (root / "scopes").mkdir()
            shutil.copyfile(ROOT / "scopes/registry.yml", root / "scopes/registry.yml")
            (root / "scopes/global.yaml").write_text("tenant: {}\n", encoding="ascii")
            injected = dict(os.environ)
            for index, scope in enumerate(("test", "prod"), 2):
                base = root / "scopes" / scope
                base.mkdir(parents=True)
                prefix = f"__{scope.upper()}_"
                values = {
                    "__TENANT_ID__": "00000000-0000-0000-0000-000000000001",
                    "__COMPANY_CODE__": "example",
                    f"{prefix}SUBSCRIPTION_ID__": f"00000000-0000-0000-0000-{index:012}",
                    f"{prefix}STATE_RG_NAME__": f"rg-{scope}-state",
                    f"{prefix}STATE_STORAGE_ACCOUNT__": f"st{scope}state",
                    f"{prefix}STATE_CONTAINER_NAME__": f"{scope}-tfstate",
                }
                (base / "env.yaml").write_text(
                    yaml.safe_dump({"global": {
                        "environment": scope, "tenant_id": "__TENANT_ID__", "company_code": "__COMPANY_CODE__",
                        "subscription_id": f"{prefix}SUBSCRIPTION_ID__",
                        "state_backend": {
                            "resource_group_name": f"{prefix}STATE_RG_NAME__",
                            "storage_account_name": f"{prefix}STATE_STORAGE_ACCOUNT__",
                            "container_name": f"{prefix}STATE_CONTAINER_NAME__",
                        },
                    }}),
                    encoding="ascii",
                )
                (base / "network").mkdir()
                (base / "network/network.yaml").write_text("network: {}\n", encoding="ascii")
                values_file = root / f"{scope}.yaml"
                values_file.write_text(yaml.safe_dump({
                    "schema_version": 1, "scope": scope, "values": values,
                }), encoding="ascii")
                injected[f"CONFIG_VALUES_{scope.upper()}_FILE"] = str(values_file)
            for scope, source in (("test", "test"), ("prod", "prod"), ("tenant", "prod")):
                with self.subTest(scope=scope):
                    result = subprocess.run(
                        [BASH, "scripts/generate-backend-config.sh", scope],
                        cwd=root, env=injected, capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    with (root / f"scopes/{scope}.backend.hcl").open(encoding="utf-8") as generated:
                        backend = hcl2.load(generated)
                    self.assertEqual(backend["resource_group_name"], f"rg-{source}-state")
                    self.assertEqual(backend["storage_account_name"], f"st{source}state")
                    self.assertEqual(backend["container_name"], f"{source}-tfstate")
