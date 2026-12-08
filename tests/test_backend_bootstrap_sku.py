import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("BASH", r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "bash")


class BackendBootstrapSkuTests(unittest.TestCase):
    def invoke(self, sku, account="stexampletest123", available="true", marker=""):
        command = 'az() { if [[ "$1 $2 $3" == "storage account check-name" ]]; then printf "%s\\n" "$TEST_AVAILABLE"; elif [[ "$1 $2 $3" == "storage account show" ]]; then printf "%s\\n" "$TEST_MARKER"; elif [[ "$1 $2" == "group exists" ]]; then printf "true\\n"; elif [[ "$1 $2" == "group show" ]]; then printf "westeurope\\n"; else printf "AZ: %s\\n" "$*"; fi; }; export -f az; bash bootstrap/01-setup-azure-backend.sh -g rg-example -l westeurope -s "$TEST_ACCOUNT" -c tfstate -k "$TEST_SKU"'
        return subprocess.run([BASH, "-c", command], cwd=ROOT, env=dict(os.environ, TEST_ACCOUNT=account, TEST_SKU=sku, TEST_AVAILABLE=available, TEST_MARKER=marker), capture_output=True, text=True, check=False)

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
