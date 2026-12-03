"""Constrained Blob name inventory; no blob-content requests are supported."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from azure_collector_preflight import ROOT, approved_manifest, catalog_digest, prepare
from azure_storage_discovery import DiscoveryError, NoRedirect, evidence, verified_account_inventory
from plan_manifest import strict_json

OPERATION = "storage_container_blob_inventory"
CONTAINER_EVIDENCE = {
    "b651b9ea6dea7ad06f880680d2a8db834b9f3d7d9d308ad7ff314b1a95292de1",
    "bd6e80f1b1270fee6e4c255633f3d3c0bba25c7f9e493e1ab6edbd6377ab7afb",
    "aa6f1bfad5a051371e5eb57ae851513f71d0580fb2743e20b8f590db502f26d4",
    "5a9c88dd947e155ca08935bbdc8ceddbf24aace11f45508b8a1350cb80b04fc0",
    "908b348f0af8f74fad002ce7b55b607a0f60f27a6372840405a834de5395fff2",
    "0f26856323a8116e8536d52da796e1f68eb03720d09a11abd5f5d842a9f9e56d",
}


def verified_targets(directory, config):
    targets = []
    for account in verified_account_inventory(directory, config):
        path = directory / f"{config['collection_id']}-containers-{account['account_name']}-1.json"
        page = strict_json(path.read_bytes())
        digest = page.get("sha256")
        if (digest != catalog_digest({k: v for k, v in page.items() if k != "sha256"})
                or page.get("source_operation") != "storage_account_blob_containers"
                or page.get("page") != 1 or page.get("account_id", "").lower() != account["resource_id"].lower()):
            raise DiscoveryError("Container evidence integrity failure")
        if digest not in CONTAINER_EVIDENCE:
            continue
        expected = "test" if account["subscription_id"] == config["subscriptions"]["test"] else "tfstate"
        found = [row for row in page["containers"] if row.get("name") == expected]
        container_id = account["resource_id"] + "/blobServices/default/containers/" + expected
        if len(found) != 1 or found[0].get("resource_id", "").lower() != container_id.lower():
            raise DiscoveryError("Container scope does not match verified evidence")
        targets.append(dict(account, container_name=expected, container_id=container_id))
    if not targets:
        raise DiscoveryError("No verified container scopes were discovered")
    expected_subscriptions = {subscription for subscription in config["subscriptions"].values()}
    if {target["subscription_id"] for target in targets} - expected_subscriptions:
        raise DiscoveryError("Container scope includes an unexpected subscription")
    return targets


def blob_transport(token, target, *, opener=None):
    account, container = target["account_name"], target["container_name"]
    if not re.fullmatch(r"[a-z0-9]{3,24}", account) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", container):
        raise DiscoveryError("Invalid Blob endpoint scope")
    base = approved_manifest()["operations"][-1]["uri_template"].format(storage_account_name=account, container_name=container)
    client = opener or build_opener(NoRedirect())

    def request(marker):
        url = base + ("&" + urlencode({"marker": marker}) if marker else "")
        req = Request(url, method="GET", headers={"Authorization": "Bearer " + token, "x-ms-version": "2023-11-03"})
        try:
            response = client.open(req, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            body = response.read(8 * 1024 * 1024 + 1)
            if response.status != 200 or response.geturl() != url or len(body) > 8 * 1024 * 1024:
                raise DiscoveryError(f"Blob list failed or redirected (HTTP {response.status})")
            return SimpleNamespace(body=body)
    return request


def collect_blob_names(target, request, *, max_pages=1000):
    marker, markers, names, pages = "", set(), set(), []
    for ordinal in range(1, max_pages + 1):
        try:
            body = request(marker).body
            if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
                raise DiscoveryError("Unsafe Blob XML")
            root = ElementTree.fromstring(body)
        except (ElementTree.ParseError, TypeError):
            raise DiscoveryError("Malformed Blob list response") from None
        if root.tag != "EnumerationResults" or len(root.findall("Blobs")) != 1 or len(root.findall("NextMarker")) != 1:
            raise DiscoveryError("Malformed Blob list response")
        current = []
        for blob in root.find("Blobs"):
            values = blob.findall("Name")
            if blob.tag != "Blob" or len(values) != 1 or values[0].text is None:
                raise DiscoveryError("Malformed Blob entry")
            name = values[0].text
            if name in names:
                raise DiscoveryError("Duplicate Blob name")
            names.add(name)
            current.append(name)
        pages.append(evidence(OPERATION, {"container_id": target["container_id"], "blob_names": current}, ordinal))
        marker = root.findtext("NextMarker") or ""
        if not marker:
            return pages
        if marker in markers or len(marker) > 8192 or any(ord(c) < 32 or ord(c) == 127 for c in marker):
            raise DiscoveryError("Invalid or repeated Blob continuation marker")
        markers.add(marker)
    raise DiscoveryError("Blob pagination limit exceeded")


def correlate(pages_by_container, subscriptions):
    targets = approved_manifest()["targets"]
    results = []
    for target in targets:
        key = target["backend"]["key"]
        matches = [container for container, pages in pages_by_container.items()
                   if any(key in page["blob_names"] for page in pages)]
        expected_subscription = subscriptions[target["storage_scope"]]
        wrong_scope = any(not container.lower().startswith("/subscriptions/" + expected_subscription + "/") for container in matches)
        results.append({"target_id": target["id"], "key": key, "matches": matches,
                        "classification": "MISSING" if not matches else "DUPLICATE_OR_CONFLICTING" if len(matches) > 1 or wrong_scope else "UNIQUE_CANDIDATE"})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--operation-36-approved", action="store_true")
    args = parser.parse_args()
    try:
        if not args.operation_36_approved:
            raise DiscoveryError("Separate live approval for operation 36 is required")
        directory = args.directory.resolve(strict=True)
        checked = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(ROOT / "scripts" / "azure_evidence_protection.ps1"), "-Path", str(directory)], capture_output=True)
        if checked.returncode:
            raise DiscoveryError("Evidence directory protection could not be verified")
        config = prepare(strict_json((directory / "discovery-collector-config.json").read_bytes()))
        if Path(config["export_directory"]) != directory:
            raise DiscoveryError("Evidence directory differs from configuration")
        targets = verified_targets(directory, config)
        token = strict_json(subprocess.run(["az.cmd", "account", "get-access-token", "--resource", "https://storage.azure.com/", "--output", "json", "--only-show-errors"], capture_output=True, check=True).stdout)
        if token["tenant"].lower() != config["collector"]["tenant_id"]:
            raise DiscoveryError("Authenticated tenant differs from approved configuration")
        identity = subprocess.run(["az.cmd", "ad", "signed-in-user", "show", "--query", "id", "--output", "tsv", "--only-show-errors"], capture_output=True, check=True).stdout.decode("ascii").strip().lower()
        if identity != config["collector"]["object_id"]:
            raise DiscoveryError("Authenticated collector differs from approved configuration")
        by_container = {}
        for target in targets:
            pages = collect_blob_names(target, blob_transport(token["accessToken"], target))
            by_container[target["container_id"]] = pages
            for page in pages:
                path = directory / f"{config['collection_id']}-blob-inventory-{target['account_name']}-{page['page']}.json"
                with path.open("x", encoding="utf-8") as file:
                    json.dump(page, file, sort_keys=True)
        results = correlate(by_container, config["subscriptions"])
        with (directory / f"{config['collection_id']}-blob-correlation.json").open("x", encoding="utf-8") as file:
            json.dump(results, file, sort_keys=True)
        print(json.dumps(results))
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"Blob inventory failed: {error if isinstance(error, DiscoveryError) else type(error).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
