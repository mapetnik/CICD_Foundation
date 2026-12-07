import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_discovery_configuration as configuration
import azure_storage_discovery as discovery
import azure_collector_preflight as preflight

TENANT = "0a1d4ffe-7385-494a-868f-2e2e048f3c57"
COLLECTOR = "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"
TEST = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
PROD = "642fc136-9247-4936-b32f-897197eeb1a7"


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
        for mock in (patch.object(discovery, "approved_manifest", return_value=manifest),
                     patch.object(preflight, "inspect_contract", return_value=manifest["targets"][:10])):
            mock.start()
            self.addCleanup(mock.stop)

    def test_generate_validated_discovery_config_without_backend(self):
        with TemporaryDirectory() as folder, patch.object(configuration.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
            result = configuration.generate(Path(folder), TENANT, COLLECTOR, TEST, PROD, "LOCAL")
            data = json.loads(result.read_text())
            self.assertEqual(data["collector"]["object_id"], COLLECTOR)
            self.assertEqual(data["subscriptions"], {"test": TEST, "prod": PROD})
            self.assertNotIn("backend", data)
            with self.assertRaises(FileExistsError):
                configuration.generate(Path(folder), TENANT, COLLECTOR, TEST, PROD, "LOCAL")

    def test_rejects_unprotected_and_reversed_subscriptions(self):
        with TemporaryDirectory() as folder:
            with patch.object(configuration.subprocess, "run", return_value=SimpleNamespace(returncode=1)):
                with self.assertRaisesRegex(ValueError, "protection"):
                    configuration.generate(Path(folder), TENANT, COLLECTOR, TEST, PROD, "LOCAL")
            with patch.object(configuration.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                with self.assertRaisesRegex(ValueError, "Subscription"):
                    configuration.generate(Path(folder), TENANT, COLLECTOR, PROD, TEST, "LOCAL")


if __name__ == "__main__":
    unittest.main()
