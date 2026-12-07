import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from azure_collector_preflight import approved_manifest, catalog_digest, ORIGINAL_MANIFEST_DIGEST
import azure_storage_discovery as discovery
from azure_storage_discovery import assess_candidate, collect_storage_accounts, DiscoveryError, https_transport, discovery_configuration

TEST = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
PROD = "642fc136-9247-4936-b32f-897197eeb1a7"
TENANT = "0a1d4ffe-7385-494a-868f-2e2e048f3c57"
GROUP, ACCOUNT = "rg-tfstate-shared", "sttfstatecicdfoundation"


def url(subscription):
    return (f"https://management.azure.com/subscriptions/{subscription}"
            "/providers/Microsoft.Storage/storageAccounts?api-version=2023-05-01")


def row(subscription=PROD, group=GROUP, account=ACCOUNT):
    return {"id": f"/subscriptions/{subscription}/resourceGroups/{group}"
                  f"/providers/Microsoft.Storage/storageAccounts/{account}",
            "name": account, "type": "Microsoft.Storage/storageAccounts", "location": "eastus"}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        # Offline transport tests use the unapproved candidate only as mocked
        # operation metadata; this does not authorize collection.
        manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
        mock = patch.object(discovery, "approved_manifest", return_value=manifest)
        mock.start()
        self.addCleanup(mock.stop)

    def test_bootstrap_requires_correct_tenant_and_subscription_scope(self):
        collector = "5fa65b7e-be7c-4828-880d-5d7a58cd90d7"
        config = discovery_configuration(TENANT, collector, {"test": TEST, "prod": PROD}, "COLLECTION")
        self.assertEqual(config["subscriptions"]["test"], TEST)
        with self.assertRaises(DiscoveryError):
            discovery_configuration(TENANT, collector, {"test": PROD, "prod": TEST}, "COLLECTION")
        with self.assertRaises(DiscoveryError):
            discovery_configuration(TEST, collector, {"test": TEST, "prod": PROD}, "COLLECTION")
    def test_https_transport_enforces_scope_and_get(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return b'{"value":[]}'
            def geturl(self): return url(PROD)
        class Opener:
            def open(self, req, timeout):
                self.request = req
                return Response()
        opener = Opener()
        request = https_transport("token", PROD, opener=opener)
        self.assertEqual(collect_storage_accounts(PROD, request)[0]["accounts"], [])
        self.assertEqual(opener.request.get_method(), "GET")
        with self.assertRaises(DiscoveryError):
            request("GET", url(TEST), follow_redirects=False)
        with self.assertRaises(DiscoveryError):
            request("POST", url(PROD), follow_redirects=False)
        with self.assertRaises(DiscoveryError):
            request("GET", url(PROD), follow_redirects=True)

    def transport(self, *responses):
        self.calls = []
        queue = iter(responses)

        def request(method, uri, *, follow_redirects):
            self.calls.append((method, uri, follow_redirects))
            payload = next(queue)
            if isinstance(payload, dict):
                return SimpleNamespace(url=uri, status=200, body=json.dumps(payload))
            status, effective = payload
            return SimpleNamespace(url=effective or uri, status=status, body="sensitive server text")

        return request

    def test_catalog_original_digest_and_ten_targets(self):
        try:
            approved_manifest()
        except ValueError:
            from azure_collector_preflight import inspect_candidate
            inspect_candidate()
            self.skipTest("Authentic approved 10-target manifest is unavailable")
        manifest = approved_manifest()
        self.assertEqual(len(manifest["operations"]), 36)
        self.assertEqual(len(manifest["targets"]), 10)
        self.assertEqual(manifest.pop("operation_inventory")["added"], ["subscription_storage_accounts", "storage_account_blob_containers", "storage_container_blob_inventory"])
        manifest["operations"].pop()
        manifest["operations"].pop()
        new = manifest["operations"].pop()
        self.assertEqual(new["required_read_permission"], "Microsoft.Storage/storageAccounts/read")
        self.assertTrue(new["requires_separate_live_approval"])
        self.assertEqual(catalog_digest(manifest), ORIGINAL_MANIFEST_DIGEST)

    def test_exact_get_and_subscription_allowlist(self):
        for subscription in (TEST, PROD):
            collect_storage_accounts(subscription, self.transport({"value": []}))
            self.assertEqual(self.calls, [("GET", url(subscription), False)])
        with self.assertRaisesRegex(DiscoveryError, "allowlist"):
            collect_storage_accounts(TENANT, self.transport())
        self.assertEqual(self.calls, [])

    def test_valid_pagination_and_redaction(self):
        link = url(PROD) + "&%24skiptoken=opaque"
        payload = dict(row(), properties={"accountKey": "hidden", "sas": "hidden", "state": "hidden"})
        pages = collect_storage_accounts(PROD, self.transport(
            {"value": [payload], "nextLink": link}, {"value": []}))
        self.assertEqual(self.calls, [("GET", url(PROD), False), ("GET", link, False)])
        self.assertEqual([page["page"] for page in pages], [1, 2])
        self.assertEqual(pages[0]["accounts"][0]["resource_id"], payload["id"])
        for page in pages:
            digest = page.pop("sha256")
            self.assertEqual(digest, catalog_digest(page))
        self.assertNotIn("hidden", repr(pages))
        self.assertNotIn("opaque", repr(pages))

    def test_pagination_loop(self):
        first = url(PROD) + "&$skiptoken=loop"
        repeat = url(PROD) + "&%24skiptoken=%6Coop"
        with self.assertRaisesRegex(DiscoveryError, "loop"):
            collect_storage_accounts(PROD, self.transport(
                {"value": [], "nextLink": first}, {"value": [], "nextLink": repeat}))
        self.assertEqual(len(self.calls), 2)

    def test_pagination_limit_fails_closed(self):
        link = url(PROD) + "&%24skiptoken=next"
        with self.assertRaisesRegex(DiscoveryError, "limit"):
            collect_storage_accounts(PROD, self.transport({"value": [], "nextLink": link}), max_pages=1)
        self.assertEqual(len(self.calls), 1)

    def test_invalid_continuations(self):
        initial = url(PROD)
        for invalid in (
            url(TEST), initial.replace("https:", "http:"), initial.replace("azure.com", "azure.com.evil.invalid"),
            initial.replace("azure.com", "azure.com:443"), initial.replace("azure.com", "user@management.azure.com"),
            initial.replace("storageAccounts", "storageAccounts/other"), initial.replace("Microsoft.Storage", "Microsoft.Compute"),
            initial.replace("2023-05-01", "2024-01-01"), initial + "&evil=true",
            initial + "&api-version=2023-05-01", initial + "#fragment", initial + "&$skiptoken=%XX",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(DiscoveryError):
                collect_storage_accounts(PROD, self.transport({"value": [], "nextLink": invalid + "&$skiptoken=x"}))
                self.fail("An invalid nextLink was accepted")
            self.assertEqual(len(self.calls), 1)

    def test_redirect_and_permission_failures(self):
        for status, effective, expected in (
            (302, None, "redirect"), (200, "https://other.invalid", "redirect"),
            (401, None, "401"), (403, None, "403"),
        ):
            with self.subTest(status=status), self.assertRaisesRegex(DiscoveryError, expected):
                collect_storage_accounts(PROD, self.transport((status, effective)))
            self.assertEqual(len(self.calls), 1)

    def test_malformed_schema_and_duplicate_names(self):
        for payload in ({}, {"value": None}, {"value": [row(TEST)]}, {"value": [{}]},
                        {"value": [row(), row(group="another-rg")]}, {"value": [], "nextLink": 22}):
            with self.subTest(payload=payload), self.assertRaises(DiscoveryError):
                collect_storage_accounts(PROD, self.transport(payload))

    def test_matching_account_remains_historical_and_wrong_group_conflicts(self):
        match = assess_candidate("prod", PROD, self.transport({"value": [row()]}))
        self.assertEqual((match["classification"], match["container_status"]), ("HISTORICAL_ONLY", "NOT_VERIFIED"))
        self.assertEqual(len(self.calls), 1)
        conflict = assess_candidate("prod", PROD, self.transport({"value": [row(group="different")]}))
        self.assertEqual(conflict["classification"], "CONFLICTING")
        test = assess_candidate("test", TEST, self.transport({"value": []}))
        self.assertEqual((test["classification"], test["account_status"]), ("HISTORICAL_ONLY", "INVALID_ACCOUNT_NAME"))

    def test_exact_container_verification_and_missing_container(self):
        config = {"subscriptions": {"test": TEST, "prod": PROD}, "collector": {"tenant_id": TENANT},
                  "targets": [{"storage_scope": "prod", "backend": {
                      "resource_group_name": GROUP, "storage_account_name": ACCOUNT, "container_name": "tfstate",
                  }}]}
        arm_id = row()["id"]
        container = arm_id + "/blobServices/default/containers/tfstate"
        for body, expected in (({"id": container, "properties": {"secret": "hidden"}}, "CONFIRMED"),
                               ((404, None), "HISTORICAL_ONLY")):
            with patch("azure_storage_discovery.prepare", return_value=config) as preflight:
                result = assess_candidate("prod", PROD, self.transport({"value": [row()]}, {"id": arm_id}, body),
                                          approved_config={})
            preflight.assert_called_once()
            self.assertEqual(result["classification"], expected)
            self.assertEqual(result["container_status"], "VERIFIED" if expected == "CONFIRMED" else "NOT_FOUND")
            self.assertEqual(self.calls[1:], [
                ("GET", f"https://management.azure.com{path}?api-version=2023-05-01", False)
                for path in (arm_id, container)
            ])
            self.assertNotIn("hidden", repr(result))
        config["targets"][0]["backend"]["container_name"] = "unapproved"
        with patch("azure_storage_discovery.prepare", return_value=config):
            result = assess_candidate("prod", PROD, self.transport({"value": [row()]}), approved_config={})
        self.assertEqual(result["classification"], "CONFLICTING")
        self.assertEqual(len(self.calls), 1)
