import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")


class BackendBootstrapSkuTests(unittest.TestCase):
    def invoke(self, sku, account="stexampletest123", available="true", marker="", containers="0", privacy="None"):
        command = r"""
az() {
  case "$1 $2 $3" in
    "storage account check-name") printf '%s\n' "$TEST_AVAILABLE" ;;
    "storage account show") if [[ "$*" == *"allowBlobPublicAccess"* ]]; then printf 'true\n'; else printf '%s\n' "$TEST_MARKER"; fi ;;
    "storage container-rm list") printf '%s\n' "$TEST_CONTAINERS" ;;
    "storage container-rm show") printf '%s\n' "$TEST_PRIVACY" ;;
    *) case "$1 $2" in
      "group exists") printf 'true\n' ;;
      "group show") printf 'westeurope\n' ;;
      *) printf 'AZ: %s\n' "$*" ;;
    esac ;;
  esac
}
export -f az
bash bootstrap/01-setup-azure-backend.sh -g rg-example -l westeurope -s "$TEST_ACCOUNT" -c tfstate -k "$TEST_SKU" -i 11111111-1111-1111-1111-111111111111
"""
        return subprocess.run([BASH, "-c", command], cwd=ROOT, env=dict(
            os.environ, TEST_ACCOUNT=account, TEST_SKU=sku, TEST_AVAILABLE=available, TEST_MARKER=marker,
            TEST_CONTAINERS=containers, TEST_PRIVACY=privacy), capture_output=True, text=True, check=False)

    def test_backend_container_is_management_plane_and_create_only(self):
        created = self.invoke("Standard_ZRS")
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertIn("storage container-rm create", created.stdout)
        self.assertIn("--public-access off", created.stdout)
        self.assertNotIn("--auth-mode", created.stdout)
        existing = self.invoke("Standard_ZRS", available="false", marker="greenfield-v1", containers="1")
        self.assertEqual(existing.returncode, 0, existing.stderr)
        self.assertNotIn("storage container-rm create", existing.stdout)
        self.assertNotEqual(self.invoke("Standard_ZRS", containers="1", privacy="Blob").returncode, 0)

    def test_configured_sku_reaches_storage_create(self):
        result = self.invoke("Standard_LRS")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--sku Standard_LRS", result.stdout)
        self.assertIn("--allow-shared-key-access false", result.stdout)

    def test_invalid_sku_or_name_fails_before_azure(self):
        for sku, account in (("unsupported", "stexampletest123"), ("Standard_ZRS", "toolongstorageaccountname12345")):
            with self.subTest(sku=sku, account=account):
                result = self.invoke(sku, account)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("AZ:", result.stdout)

    def test_existing_unowned_account_is_not_adopted(self):
        result = self.invoke("Standard_ZRS", available="false", marker="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a dedicated foundation backend", result.stderr)
        self.assertNotIn("AZ:", result.stdout)
        result = self.invoke("Standard_ZRS", available="false", marker="greenfield-v1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("AZ: storage account create", result.stdout)


if __name__ == "__main__":
    unittest.main()
