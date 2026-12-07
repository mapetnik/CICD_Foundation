"""Offline PowerShell-to-Python Blob collector test driver."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_blob_inventory as blob
import azure_storage_discovery as discovery
import azure_collector_preflight as preflight

manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
manifest["targets"] = manifest["targets"][:10]
patch.object(blob, "approved_manifest", return_value=manifest).start()
patch.object(discovery, "approved_manifest", return_value=manifest).start()
patch.object(preflight, "inspect_contract", return_value=manifest["targets"]).start()

test = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
prod = "642fc136-9247-4936-b32f-897197eeb1a7"
targets = []
for i in range(6):
    subscription = test if i == 0 else prod
    account = f"fixtureaccount{i}"
    container = "test" if i == 0 else "tfstate"
    targets.append({"account_name": account, "container_name": container, "container_id": f"/subscriptions/{subscription}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/{account}/blobServices/default/containers/{container}"})

def fake_run(args, **kwargs):
    if "azure_evidence_protection.ps1" in str(args): return SimpleNamespace(returncode=0)
    if "get-access-token" in args: return SimpleNamespace(stdout=json.dumps({"tenant": "0a1d4ffe-7385-494a-868f-2e2e048f3c57", "accessToken": "mock-token"}).encode())
    if "signed-in-user" in args: return SimpleNamespace(stdout=b"5fa65b7e-be7c-4828-880d-5d7a58cd90d7")
    raise AssertionError("Unexpected subprocess")

class Response:
    status = 200
    def __init__(self, url): self.url = url
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def geturl(self): return self.url
    def read(self, size): return b"<EnumerationResults><Blobs/><NextMarker/></EnumerationResults>"

class Opener:
    def open(self, request, timeout): return Response(request.full_url)

sys.argv = [sys.argv[1], *sys.argv[2:]]
with patch.object(blob.subprocess, "run", side_effect=fake_run), patch.object(blob, "verified_targets", return_value=targets), patch.object(blob, "build_opener", return_value=Opener()):
    sys.exit(blob.main())
