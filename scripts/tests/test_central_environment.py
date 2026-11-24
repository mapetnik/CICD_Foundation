import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import hcl2


ROOT = Path(__file__).resolve().parents[2]
BASH = os.environ.get("BASH", "bash")


class CentralEnvironmentTest(unittest.TestCase):
    def test_backend_generator_uses_central_scope_and_tenant_uses_prod(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "scripts").mkdir()
            generator = root / "scripts/generate-backend-config.sh"
            shutil.copyfile(ROOT / "scripts/generate-backend-config.sh", generator)
            for scope in ("test", "prod"):
                base = root / "environments" / scope
                base.mkdir(parents=True)
                (base / "00-global.yaml").write_text(
                    f"global:\n  state_backend:\n    resource_group_name: rg-{scope}-state\n"
                    f"    storage_account_name: st{scope}state\n    container_name: {scope}-tfstate\n",
                    encoding="utf-8",
                )
            for scope, source in (("test", "test"), ("prod", "prod"), ("tenant", "prod")):
                with self.subTest(scope=scope):
                    result = subprocess.run(
                        [BASH, "scripts/generate-backend-config.sh", scope],
                        cwd=root, capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    with (root / f"environments/{scope}.backend.hcl").open(encoding="utf-8") as generated:
                        backend = hcl2.load(generated)
                    self.assertEqual(backend["resource_group_name"], f"rg-{source}-state")
                    self.assertEqual(backend["storage_account_name"], f"st{source}state")
                    self.assertEqual(backend["container_name"], f"{source}-tfstate")
