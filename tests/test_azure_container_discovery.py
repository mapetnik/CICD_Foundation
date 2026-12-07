import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import azure_storage_discovery as discovery

TEST = "34fa6ea2-e323-4f68-b5d4-2114f4badc12"
PROD = "642fc136-9247-4936-b32f-897197eeb1a7"


class ContainerDiscoveryTests(unittest.TestCase):
    def setUp(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/security/azure-collection-manifest.json").read_text())
        mock = patch.object(discovery, "approved_manifest", return_value=manifest)
        mock.start()
        self.addCleanup(mock.stop)

    def test_eighteen_bound_accounts_and_container_reads(self):
        with TemporaryDirectory() as raw:
            directory = Path(raw)
            config = {"collection_id": "FIXTURE", "subscriptions": {"test": TEST, "prod": PROD}}
            hashes = {}
            for scope, count in (("test", 8), ("prod", 10)):
                subscription = config["subscriptions"][scope]
                accounts = []
                for number in range(count):
                    name = f"{scope}account{number}"
                    accounts.append({"subscription_id": subscription, "resource_group": "fixture-rg", "account_name": name,
                                     "resource_id": f"/subscriptions/{subscription}/resourceGroups/fixture-rg/providers/Microsoft.Storage/storageAccounts/{name}", "location": "westeurope"})
                page = discovery.evidence(discovery.OPERATION, {"subscription_id": subscription, "accounts": accounts}, 1)
                hashes[scope] = page["sha256"]
                (directory / f"FIXTURE-{subscription}-1.json").write_text(json.dumps(page), encoding="utf-8")
            with patch.object(discovery, "INVENTORY_HASHES", hashes):
                inventory = discovery.verified_account_inventory(directory, config)
                self.assertEqual(len(inventory), 18)
                for account in inventory:
                    def request(method, uri, *, follow_redirects):
                        self.assertEqual(method, "GET")
                        self.assertFalse(follow_redirects)
                        self.assertIn(account["resource_id"] + "/blobServices/default/containers?", uri)
                        item = {"name": "tfstate", "id": account["resource_id"] + "/blobServices/default/containers/tfstate", "type": "Microsoft.Storage/storageAccounts/blobServices/containers"}
                        return SimpleNamespace(url=uri, status=200, body=json.dumps({"value": [item]}))
                    self.assertEqual(discovery.collect_blob_containers(account, request)[0]["containers"][0]["name"], "tfstate")
                path = directory / f"FIXTURE-{TEST}-1.json"
                page = json.loads(path.read_text())
                page["accounts"][0]["account_name"] = "tampered"
                path.write_text(json.dumps(page))
                with self.assertRaises(discovery.DiscoveryError):
                    discovery.verified_account_inventory(directory, config)

    def test_rejects_redirect_continuation_and_cross_account(self):
        account_id = f"/subscriptions/{PROD}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/account123"
        account = {"resource_id": account_id}
        def request_for(body, status=200):
            return lambda method, uri, follow_redirects: SimpleNamespace(url=uri, status=status, body=json.dumps(body))
        for body, status in (({}, 302), ({"value": [], "nextLink": "https://evil.invalid"}, 200),
                             ({"value": [{"name": "tfstate", "id": account_id.replace("account123", "other123") + "/blobServices/default/containers/tfstate", "type": "Microsoft.Storage/storageAccounts/blobServices/containers"}]}, 200)):
            with self.subTest(body=body), self.assertRaises(discovery.DiscoveryError):
                discovery.collect_blob_containers(account, request_for(body, status))

    def test_valid_container_pagination_and_loop_rejection(self):
        account_id = f"/subscriptions/{PROD}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/account123"
        initial = discovery.definitions(discovery.ROOT)[discovery.CONTAINER_OPERATION]["uri_template"].format(account_scope=account_id)
        link = initial + "&%24skipToken=cursor"
        def run(pages, max_pages=1000):
            responses = iter(pages)
            return discovery.collect_blob_containers({"resource_id": account_id}, lambda method, uri, follow_redirects: SimpleNamespace(url=uri, status=200, body=json.dumps(next(responses))), max_pages=max_pages)
        self.assertEqual(len(run([{"value": [], "nextLink": link}, {"value": []}])), 2)
        with self.assertRaises(discovery.DiscoveryError):
            run([{"value": [], "nextLink": link}, {"value": [], "nextLink": link}])
        with self.assertRaises(discovery.DiscoveryError):
            run([{"value": [], "nextLink": link}], max_pages=1)


if __name__ == "__main__":
    unittest.main()
