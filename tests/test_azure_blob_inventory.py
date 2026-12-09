import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import subprocess
import os
import io
import shutil
from contextlib import redirect_stdout

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_blob_inventory as blob
from azure_storage_discovery import DiscoveryError, evidence

TEST = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
PROD = "642fc136-9247-4936-b32f-897197eeb1a7"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")


def xml(names, marker=""):
    return ("<EnumerationResults><Blobs>" + "".join("<Blob><Name>" + name + "</Name></Blob>" for name in names) + "</Blobs><NextMarker>" + marker + "</NextMarker></EnumerationResults>").encode()


class BlobInventoryTests(unittest.TestCase):
    def setUp(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
        manifest["targets"] = manifest["targets"][:10]
        mock = patch.object(blob, "approved_manifest", return_value=manifest)
        mock.start()
        self.addCleanup(mock.stop)

    def test_powershell_to_blob_inventory_with_mocked_https(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            config = {"phase": "subscription_storage_discovery", "collection_id": "LOCAL", "collector": {"tenant_id": "0a1d4ffe-7385-494a-868f-2e2e048f3c57", "object_id": "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"}, "subscriptions": {"test": TEST, "prod": PROD}, "export_directory": str(directory)}
            (directory / "discovery-collector-config.json").write_text(json.dumps(config))
            if os.name == "nt":
                wrapper = directory / "python.cmd"
                wrapper.write_text(f'@"{sys.executable}" "{root / "tests" / "azure_blob_fixture_driver.py"}" %*\n')
            else:
                wrapper = directory / "python-fixture"
                wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{root / "tests" / "azure_blob_fixture_driver.py"}" "$@"\n')
                wrapper.chmod(0o700)
            fixture = directory / "invoke.ps1"
            fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{root / 'scripts' / 'azure_collection_helper.ps1'}' -CatalogPath '{root / 'docs' / 'evidence' / 'security' / 'azure-collection-manifest.json'}' -ProtectedEvidenceDirectory '{directory}' -ApprovedCollectionId LOCAL -OperationId storage_container_blob_inventory -TargetId prod/network -SubjectId inventory -AzureScope / -Parameters @{{}} -Operation36Approval -PythonInterpreter '{wrapper}'")
            result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True, env=os.environ.copy())
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(list(directory.glob("LOCAL-blob-inventory-*.json"))), 6)
            self.assertEqual(len(json.loads((directory / "LOCAL-blob-correlation.json").read_text())), 10)

    def test_main_exports_only_mocked_names_and_correlation(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            target = {"account_name": "fixtureaccount", "container_name": "tfstate", "container_id": f"/subscriptions/{PROD}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/fixtureaccount/blobServices/default/containers/tfstate"}
            config = {"export_directory": str(directory), "collector": {"tenant_id": "0a1d4ffe-7385-494a-868f-2e2e048f3c57", "object_id": "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"}, "subscriptions": {"test": TEST, "prod": PROD}, "collection_id": "LOCAL"}
            (directory / "discovery-collector-config.json").write_text("{}")
            def fake_run(args, **kwargs):
                if "azure_evidence_protection.ps1" in str(args): return SimpleNamespace(returncode=0)
                if "get-access-token" in args: return SimpleNamespace(stdout=json.dumps({"tenant": config["collector"]["tenant_id"], "accessToken": "secret"}).encode())
                if "signed-in-user" in args: return SimpleNamespace(stdout=config["collector"]["object_id"].encode())
                raise AssertionError("Unexpected subprocess")
            key = blob.approved_manifest()["targets"][0]["backend"]["key"]
            argv = ["collector", "--directory", str(directory), "--operation-36-approved"]
            with patch.object(sys, "argv", argv), patch.object(blob, "prepare", return_value=config), patch.object(blob, "verified_targets", return_value=[target]), patch.object(blob.subprocess, "run", side_effect=fake_run), patch.object(blob, "blob_transport", return_value=lambda marker: SimpleNamespace(body=xml([key]))), redirect_stdout(io.StringIO()):
                self.assertEqual(blob.main(), 0)
            page = json.loads((directory / "LOCAL-blob-inventory-fixtureaccount-1.json").read_text())
            self.assertEqual(page["blob_names"], [key])
            self.assertNotIn("secret", json.dumps(page))
            self.assertEqual(json.loads((directory / "LOCAL-blob-correlation.json").read_text())[0]["classification"], "UNIQUE_CANDIDATE")

    def test_powershell_refuses_unapproved_blob_inventory(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            fixture = Path(folder) / "invoke.ps1"
            helper = root / "scripts" / "azure_collection_helper.ps1"
            manifest = root / "docs" / "evidence" / "security" / "azure-collection-manifest.json"
            fixture.write_text(f"$ErrorActionPreference='Stop'\n& '{helper}' -CatalogPath '{manifest}' -ProtectedEvidenceDirectory '{folder}' -ApprovedCollectionId LOCAL -OperationId storage_container_blob_inventory -TargetId prod/network -SubjectId inventory -AzureScope / -Parameters @{{}}", encoding="utf-8")
            result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(fixture)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("approval", result.stderr)

    def test_redirect_and_unexpected_effective_url_rejected(self):
        target = {"account_name": "fixtureaccount", "container_name": "tfstate", "container_id": "id"}
        class Response:
            def __init__(self, uri, status): self.uri, self.status = uri, status
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def geturl(self): return self.uri
            def read(self, size): return xml([])
        for status, redirect in ((302, False), (200, True)):
            class Opener:
                def open(self, req, timeout): return Response("https://other.invalid" if redirect else req.full_url, status)
            with self.subTest(status=status), self.assertRaises(DiscoveryError):
                blob.collect_blob_names(target, blob.blob_transport("token", target, opener=Opener()))

    def test_scope_uses_verified_container_evidence(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            config = {"collection_id": "LOCAL", "subscriptions": {"test": TEST, "prod": PROD}}
            accounts, hashes = [], set()
            for index in range(6):
                subscription = TEST if index == 0 else PROD
                name = f"account{index}"
                account_id = f"/subscriptions/{subscription}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/{name}"
                account = {"account_name": name, "subscription_id": subscription, "resource_id": account_id}
                accounts.append(account)
                container = "test" if index == 0 else "tfstate"
                page = evidence("storage_account_blob_containers", {"account_id": account_id, "containers": [{"name": container, "resource_id": account_id + "/blobServices/default/containers/" + container}]}, 1)
                hashes.add(page["sha256"])
                (directory / f"LOCAL-containers-{name}-1.json").write_text(json.dumps(page))
            with patch.object(blob, "verified_account_inventory", return_value=accounts), patch.object(blob, "CONTAINER_EVIDENCE", hashes):
                self.assertEqual(len(blob.verified_targets(directory, config)), 6)
                path = directory / "LOCAL-containers-account0-1.json"
                data = json.loads(path.read_text())
                data["containers"][0]["name"] = "altered"
                path.write_text(json.dumps(data))
                with self.assertRaises(DiscoveryError): blob.verified_targets(directory, config)

    def test_pagination_and_scope_are_list_only(self):
        target = {"account_name": "fixtureaccount", "container_name": "tfstate", "container_id": "id"}
        calls = []
        class Response:
            status = 200
            def __init__(self, uri, body): self.uri, self.body = uri, body
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def geturl(self): return self.uri
            def read(self, size): return self.body
        class Opener:
            def open(self, req, timeout):
                calls.append(req.full_url)
                return Response(req.full_url, xml(["one"], "opaque") if len(calls) == 1 else xml(["two"]))
        pages = blob.collect_blob_names(target, blob.blob_transport("token", target, opener=Opener()))
        self.assertEqual([p["blob_names"] for p in pages], [["one"], ["two"]])
        self.assertTrue(all(urlsplit(url).path == "/tfstate" and "comp=list" in url for url in calls))
        self.assertIn("marker=opaque", calls[1])

    def test_rejects_malformed_loop_and_limit(self):
        target = {"container_id": "id"}
        for body in (b"<broken", b"<!DOCTYPE x><EnumerationResults/>", b"<EnumerationResults><NextMarker/></EnumerationResults>"):
            with self.subTest(body=body), self.assertRaises(DiscoveryError):
                blob.collect_blob_names(target, lambda marker: SimpleNamespace(body=body))
        with self.assertRaises(DiscoveryError):
            blob.collect_blob_names(target, lambda marker: SimpleNamespace(body=xml([], "again")))
        with self.assertRaises(DiscoveryError):
            blob.collect_blob_names(target, lambda marker: SimpleNamespace(body=xml([], "next")), max_pages=1)

    def test_exact_key_correlation(self):
        targets = blob.approved_manifest()["targets"]
        key = targets[0]["backend"]["key"]
        good = f"/subscriptions/{PROD}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/account/blobServices/default/containers/tfstate"
        wrong = good.replace(PROD, TEST)
        page = {"blob_names": [key]}
        subs = {"test": TEST, "prod": PROD}
        self.assertEqual(blob.correlate({good: [page]}, subs)[0]["classification"], "UNIQUE_CANDIDATE")
        self.assertEqual(blob.correlate({good: [page], wrong: [page]}, subs)[0]["classification"], "DUPLICATE_OR_CONFLICTING")
        self.assertEqual(blob.correlate({}, subs)[0]["classification"], "MISSING")


if __name__ == "__main__":
    unittest.main()
