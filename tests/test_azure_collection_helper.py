import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
import os
import re
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts" / "azure_collection_helper.ps1"
MANIFEST = ROOT / "docs" / "evidence" / "security" / "azure-collection-manifest.json"
PROD = "642fc136-9247-4936-b32f-897197eeb1a7"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")


def python_launcher(directory, driver):
    if os.name == "nt":
        path = directory / "python.cmd"
        path.write_text(f'@"{sys.executable}" "{driver}" %*\n', encoding="utf-8")
    else:
        path = directory / "python-fixture"
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{driver}" "$@"\n', encoding="utf-8")
        path.chmod(0o700)
    return path


class AzureCollectionHelperTests(unittest.TestCase):
    def test_all_original_manifest_placeholders_are_accepted(self):
        tenant = "0a1d4ffe-7385-494a-868f-2e2e048f3c57"
        guid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        subscription = f"/subscriptions/{PROD}"
        resource_group = f"{subscription}/resourceGroups/fixture-rg"
        account = f"{resource_group}/providers/Microsoft.Storage/storageAccounts/fixtureaccount"
        container = f"{account}/blobServices/default/containers/tfstate"
        values = {
            "subscription_scope": subscription,
            "resource_group_scope": resource_group,
            "tenant_root_group_scope": f"/providers/Microsoft.Management/managementGroups/{tenant}",
            "account_scope": account,
            "container_scope": container,
            "private_endpoint_id": f"{resource_group}/providers/Microsoft.Network/privateEndpoints/fixture-pe",
            "private_dns_zone_id": f"{subscription}/providers/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net",
            "authorization_scope": container,
            "role_definition_id": f"{subscription}/providers/Microsoft.Authorization/roleDefinitions/{guid}",
            "storage_account_name": "fixtureaccount",
            "client_id": guid,
            "principal_id": guid,
            "application_object_id": guid,
            "group_id": guid,
        }
        with TemporaryDirectory() as raw:
            folder = Path(raw)
            fixture = folder / "placeholder.ps1"
            catalog = json.loads(MANIFEST.read_text(encoding="utf-8"))
            fixtures = []
            for operation in catalog["operations"][:33]:
                placeholders = re.findall(r"\{([^}]+)\}", operation["uri_template"])
                parameters = ";".join(f"{name}='{values[name]}'" for name in placeholders)
                fixtures.append(
                    f"& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{folder}' "
                    f"-ApprovedCollectionId LOCAL -OperationId {operation['id']} -TargetId prod/network "
                    f"-SubjectId '{guid}' -AzureScope '{container}' -Parameters @{{{parameters}}} "
                    f"-Request {{ param($u) '{{\"value\":[]}}' }} -SeparateLiveReadOnlyApproval")
            fixture.write_text("$ErrorActionPreference='Stop'\n" + "\n".join(fixtures), encoding="utf-8")
            result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(list(folder.glob("*.json"))), 33)

    def test_operation35_requires_separate_approval(self):
        with TemporaryDirectory() as raw:
            fixture = Path(raw) / "approval.ps1"
            account_id = f"/subscriptions/{PROD}/resourceGroups/fixture-rg/providers/Microsoft.Storage/storageAccounts/prodaccount0"
            fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{raw}' -ApprovedCollectionId LOCAL -OperationId storage_account_blob_containers -TargetId prod/network -SubjectId '{account_id}' -AzureScope '{account_id}' -Parameters @{{subscriptionId='{PROD}';account_scope='{account_id}'}}", encoding="utf-8")
            result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("approval", result.stderr)

    def test_operation35_powershell_python_protected_export(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import azure_storage_discovery as discovery
        test = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
        with TemporaryDirectory() as raw:
            folder = Path(raw)
            config = {"phase": "subscription_storage_discovery", "collection_id": "LOCAL", "collector": {"tenant_id": "0a1d4ffe-7385-494a-868f-2e2e048f3c57", "object_id": "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"}, "subscriptions": {"test": test, "prod": PROD}, "export_directory": str(folder)}
            (folder / "discovery-collector-config.json").write_text(json.dumps(config), encoding="utf-8")
            hashes = {}
            all_accounts = []
            for scope, count in (("test", 8), ("prod", 10)):
                subscription = config["subscriptions"][scope]
                accounts = []
                for number in range(count):
                    name = f"{scope}account{number}"
                    row = {"subscription_id": subscription, "resource_group": "fixture-rg", "account_name": name, "resource_id": f"/subscriptions/{subscription}/resourceGroups/fixture-rg/providers/Microsoft.Storage/storageAccounts/{name}", "location": "westeurope"}
                    accounts.append(row)
                all_accounts.extend(accounts)
                page = discovery.evidence(discovery.OPERATION, {"subscription_id": subscription, "accounts": accounts}, 1)
                hashes[scope] = page["sha256"]
                (folder / f"LOCAL-{subscription}-1.json").write_text(json.dumps(page), encoding="utf-8")
            wrapper = python_launcher(folder, ROOT / "tests" / "azure_discovery_fixture_driver.py")
            fixture = folder / "invoke.ps1"
            for account in all_accounts:
                account_id = account["resource_id"]
                subscription = account["subscription_id"]
                scope = "test" if subscription == test else "prod"
                fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{folder}' -ApprovedCollectionId LOCAL -OperationId storage_account_blob_containers -TargetId {scope}/network -SubjectId '{account_id}' -AzureScope '{account_id}' -Parameters @{{subscriptionId='{subscription}';account_scope='{account_id}'}} -Operation35Approval -PythonInterpreter '{wrapper}'", encoding="utf-8")
                env = dict(os.environ, PHASE2B_TEST_SCENARIO="container", PHASE2B_TEST_SUBSCRIPTION=subscription, PHASE2B_TEST_INVENTORY_HASHES=json.dumps(hashes))
                result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, env=env, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                exported = json.loads((folder / f"LOCAL-containers-{account['account_name']}-1.json").read_text())
                self.assertEqual(exported["account_id"], account_id)
                self.assertEqual(exported["containers"][0]["name"], "tfstate")

    def test_powershell_python_collector_chain_and_failures(self):
        tenant = "0a1d4ffe-7385-494a-868f-2e2e048f3c57"
        collector = "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"
        test = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
        for scenario in ("success", "unprotected", "tenant", "identity", "redirect", "malformed", "escape", "collision"):
            with self.subTest(scenario=scenario), TemporaryDirectory() as raw:
                folder = Path(raw)
                config = {"phase": "subscription_storage_discovery", "collection_id": "LOCAL", "collector": {"tenant_id": tenant, "object_id": collector}, "subscriptions": {"test": test, "prod": PROD}, "export_directory": str(folder)}
                (folder / "discovery-collector-config.json").write_text(json.dumps(config), encoding="utf-8")
                if scenario == "collision":
                    (folder / f"LOCAL-{PROD}-1.json").write_text("preserved", encoding="utf-8")
                driver = ROOT / "tests" / "azure_discovery_fixture_driver.py"
                wrapper = python_launcher(folder, driver)
                fixture = folder / "invoke.ps1"
                fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{folder}' -ApprovedCollectionId LOCAL -OperationId subscription_storage_accounts -TargetId prod/network -SubjectId /subscriptions/{PROD} -AzureScope /subscriptions/{PROD} -Parameters @{{subscriptionId='{PROD}'}} -SeparateLiveReadOnlyApproval -PythonInterpreter '{wrapper}'", encoding="utf-8")
                env = dict(os.environ, PHASE2B_TEST_SCENARIO=scenario, PHASE2B_TEST_SUBSCRIPTION=PROD)
                result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, env=env, check=False)
                pages = list(folder.glob("LOCAL-*.json"))
                if scenario == "success":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(len(pages), 2)
                    self.assertEqual(len(json.loads(result.stdout)), 2)
                else:
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    if scenario == "collision":
                        self.assertEqual(len(pages), 1)
                        self.assertEqual(pages[0].read_text(), "preserved")
                    else:
                        self.assertEqual(pages, [])

    def test_live_branch_rejects_mismatched_evidence_scope(self):
        with TemporaryDirectory() as raw:
            fixture = Path(raw) / "scope.ps1"
            fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{raw}' -ApprovedCollectionId LOCAL -OperationId subscription_storage_accounts -TargetId prod/network -SubjectId /subscriptions/{PROD} -AzureScope /subscriptions/00000000-0000-0000-0000-000000000000 -Parameters @{{subscriptionId='{PROD}'}} -SeparateLiveReadOnlyApproval", encoding="utf-8")
            result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("scope or target", result.stderr)
    def run_helper(self, directory, subscription=PROD):
        fixture = directory / "fixture.ps1"
        payload = json.dumps({"value": [{"id": f"/subscriptions/{PROD}/resourceGroups/rg-live/providers/Microsoft.Storage/storageAccounts/liveaccount", "name": "liveaccount", "type": "Microsoft.Storage/storageAccounts", "location": "westeurope"}]})
        fixture.write_text(f"& '{HELPER}' -CatalogPath '{MANIFEST}' -ProtectedEvidenceDirectory '{directory}' -ApprovedCollectionId LOCAL -OperationId subscription_storage_accounts -TargetId prod/network -SubjectId /subscriptions/{subscription} -AzureScope /subscriptions/{subscription} -Parameters @{{subscriptionId='{subscription}'}} -SeparateLiveReadOnlyApproval -Request {{ param($u) '{payload.replace("'", "''")}' }} | ConvertTo-Json -Compress", encoding="utf-8")
        return subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, check=False)

    def test_offline_operation_34_exports_actual_metadata(self):
        with TemporaryDirectory() as raw:
            result = self.run_helper(Path(raw))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["account_name"], "liveaccount")
            self.assertEqual(json.loads(result.stdout)["resource_group"], "rg-live")
            index = json.loads((Path(raw) / "evidence-index.jsonl").read_text(encoding="ascii"))
            self.assertEqual(index["source_operation"], "subscription_storage_accounts")
            self.assertTrue((Path(raw) / index["provenance"]["raw_file"]).is_file())

    def test_manifest_allowlist_rejects_unapproved_subscription(self):
        with TemporaryDirectory() as raw:
            result = self.run_helper(Path(raw), "00000000-0000-0000-0000-000000000000")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("allowlist", result.stderr)


if __name__ == "__main__":
    unittest.main()
