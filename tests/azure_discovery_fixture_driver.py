"""Offline subprocess fixture for the PowerShell collector integration tests."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_storage_discovery as discovery
import azure_collector_preflight as preflight

manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
mock_manifest = patch.object(discovery, "approved_manifest", return_value=manifest)
mock_contract = patch.object(preflight, "inspect_contract", return_value=manifest["targets"][:10])
mock_manifest.start()
mock_contract.start()

scenario = os.environ["PHASE2B_TEST_SCENARIO"]
subscription = os.environ["PHASE2B_TEST_SUBSCRIPTION"]
initial = discovery.definitions(discovery.ROOT)[discovery.OPERATION]["uri_template"].format(subscriptionId=subscription)
calls = 0


def fake_run(args, **kwargs):
    if "azure_evidence_protection.ps1" in str(args):
        return SimpleNamespace(returncode=1 if scenario == "unprotected" else 0)
    if "get-access-token" in args:
        return SimpleNamespace(stdout=json.dumps({"tenant": "00000000-0000-0000-0000-000000000000" if scenario == "tenant" else "0a1d4ffe-7385-494a-868f-2e2e048f3c57", "accessToken": "mock"}).encode())
    if "signed-in-user" in args:
        return SimpleNamespace(stdout=("00000000-0000-0000-0000-000000000000" if scenario == "identity" else "5fa65b7e-be7c-4828-880d-5d7a58cd90d7").encode())
    raise AssertionError("Unexpected subprocess")


class Response:
    def __init__(self, uri, status, body): self.uri, self.status, self.body = uri, status, body
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def geturl(self): return self.uri
    def read(self, size): return self.body


class Opener:
    def open(self, request, timeout):
        global calls
        calls += 1
        if scenario == "redirect": return Response(request.full_url, 302, b"")
        if scenario == "malformed": return Response(request.full_url, 200, b"invalid json")
        if scenario == "container":
            account_id = sys.argv[sys.argv.index("--account-id") + 1]
            item = {"name": "tfstate", "id": account_id + "/blobServices/default/containers/tfstate", "type": "Microsoft.Storage/storageAccounts/blobServices/containers"}
            return Response(request.full_url, 200, json.dumps({"value": [item]}).encode())
        if scenario == "escape": payload = {"value": [], "nextLink": initial.replace(subscription, "34fa6ea2-e323-4f68-b5d4-2114f4badc12") + "&%24skiptoken=x"}
        elif calls == 1: payload = {"value": [], "nextLink": initial + "&%24skiptoken=x"}
        else: payload = {"value": []}
        return Response(request.full_url, 200, json.dumps(payload).encode())


sys.argv = [sys.argv[1], *sys.argv[2:]]
fixture_hashes = json.loads(os.environ.get("PHASE2B_TEST_INVENTORY_HASHES", "{}"))
if fixture_hashes:
    discovery.INVENTORY_HASHES = fixture_hashes
with patch.object(discovery.subprocess, "run", side_effect=fake_run), patch.object(discovery, "build_opener", return_value=Opener()):
    sys.exit(discovery.main())
