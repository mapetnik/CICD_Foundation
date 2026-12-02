from copy import deepcopy
from pathlib import Path
import unittest

from scripts.environment_config import load_config
from scripts.gallery_config import validate_managed_gallery


ROOT = Path(__file__).resolve().parents[2]


class ManagedGalleryTest(unittest.TestCase):
    def test_active_definition_and_version_use_independent_gates(self):
        fixture = load_config(ROOT / "tests/fixtures/platform-managed-gallery.yaml")
        validate_managed_gallery(fixture)
        image = fixture["image_definitions"]["office-worker"]
        version = image["versions"]["1.0.2"]
        version["managed_image_id"] = "__PROD_OFFICE_WORKER_MANAGED_IMAGE_ID__"
        with self.assertRaisesRegex(ValueError, "managed_image_id"):
            validate_managed_gallery(fixture)
        version["enabled"] = False
        validate_managed_gallery(fixture)
        image["identifier"]["sku"] = "__PROD_MISSING_SKU__"
        with self.assertRaisesRegex(ValueError, "publisher, offer and SKU"):
            validate_managed_gallery(fixture)

    def test_prod_split_has_no_external_definition_id(self):
        directory = ROOT / "environments/prod/03-platform/shared-images"
        config = load_config(directory)
        validate_managed_gallery(config)
        windows = load_config(directory / "definitions/01-win11-avd.yaml")["image_definitions"]
        linux = load_config(directory / "definitions/02-github-runner-ubuntu.yaml")["image_definitions"]
        self.assertEqual(set(windows), {"office-worker", "heavy-dev"})
        self.assertEqual(set(linux), {"github-runner-ubuntu"})
        self.assertTrue(all(image["os_type"] == "Windows" for image in windows.values()))
        self.assertEqual(linux["github-runner-ubuntu"]["os_type"], "Linux")
        active = deepcopy(config)
        active["compute_gallery"]["enabled"] = True
        for image in active["image_definitions"].values():
            image["enabled"] = True
        validate_managed_gallery(active)
