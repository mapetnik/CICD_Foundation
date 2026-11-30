"""Bounded ARM metadata discovery. The caller supplies an approved GET transport."""

from datetime import datetime, timezone
from hashlib import sha256
import re
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from types import SimpleNamespace
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from azure_collector_preflight import ROOT, UUID, approved_manifest, catalog_digest, prepare
from plan_manifest import strict_json

OPERATION = "subscription_storage_accounts"
CONTAINER_OPERATION = "storage_account_blob_containers"
INVENTORY_HASHES = {"test": "70ed1be4fb98101a879c56adf443886269d08aa056218b921b5f654f7e9f6e4c", "prod": "a555f1f36fe60922470574b6b958b5c4347f12c1a1175c03e2fb3163107110af"}
CANDIDATES = {
    "test": ("rg-tfstate-shared-test", "sttfstatecicdfoundationtest", "tfstate"),
    "prod": ("rg-tfstate-shared", "sttfstatecicdfoundation", "tfstate"),
}
ACCOUNT = r"[a-z0-9]{3,24}"
ACCOUNT_ID = re.compile(
    r"/subscriptions/([a-f0-9-]+)/resourceGroups/([a-zA-Z0-9_.()-]{1,90})"
    r"/providers/Microsoft\.Storage/storageAccounts/(" + ACCOUNT + r")",
    re.IGNORECASE,
)
BACKEND_FIELDS = ("resource_group_name", "storage_account_name", "container_name")


class DiscoveryError(ValueError):
    """Diagnostics suitable for evidence logs."""


def discovery_configuration(tenant, collector, subscriptions, collection_id):
    """Validate the discovery bootstrap without requiring backend coordinates."""
    operation = definitions(ROOT)[OPERATION]
    if identifier_digest(tenant) != operation["tenant_sha256"]:
        raise DiscoveryError("Collector tenant differs from the approved manifest")
    identifier_digest(collector)
    expected = operation["subscription_sha256"]
    if not isinstance(subscriptions, dict) or set(subscriptions) != set(expected):
        raise DiscoveryError("Both approved subscription mappings are required")
    if any(identifier_digest(subscriptions[scope]) != digest for scope, digest in expected.items()):
        raise DiscoveryError("Subscription scope differs from the approved manifest")
    if not isinstance(collection_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", collection_id):
        raise DiscoveryError("Invalid collection reference")
    return {"collection_id": collection_id, "collector": {"tenant_id": tenant.lower(), "object_id": collector.lower()},
            "subscriptions": {scope: value.lower() for scope, value in subscriptions.items()}}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_transport(token, subscription, *, opener=None, account_scope=None):
    """Bound bearer-token GETs to the manifest's single subscription endpoint."""
    operation = definitions(ROOT)[OPERATION]
    if identifier_digest(subscription) not in operation["subscription_sha256"].values():
        raise DiscoveryError("Subscription is outside the discovery allowlist")
    initial = (definitions(ROOT)[CONTAINER_OPERATION]["uri_template"].format(account_scope=account_scope)
               if account_scope else operation["uri_template"].format(subscriptionId=subscription.lower()))
    client = opener or build_opener(NoRedirect())

    def request(method, url, *, follow_redirects):
        if method != "GET" or follow_redirects:
            raise DiscoveryError("Only redirect-free GET is permitted")
        if url != initial:
            if account_scope:
                container_continuation(url, initial, set())
            else:
                continuation(url, initial, set())
        req = Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"}, method="GET")
        try:
            response = client.open(req, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            body = response.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise DiscoveryError("ARM response exceeds size limit")
            return SimpleNamespace(url=response.geturl(), status=response.status, body=body)
    return request


def definitions(root):
    return {op["id"]: op for op in approved_manifest(root)["operations"]}


def identifier_digest(value):
    if not isinstance(value, str) or not re.fullmatch(UUID, value):
        raise DiscoveryError("Malformed ARM identifier")
    return sha256(value.lower().encode("ascii")).hexdigest()


def read_metadata(request, operation, url):
    # The adapter must return the original HTTP response and disable redirects.
    try:
        response = request(operation["method"], url, follow_redirects=False)
    except Exception:
        raise DiscoveryError("ARM GET transport failed") from None
    if response.url != url or 300 <= response.status < 400:
        raise DiscoveryError("ARM GET redirect rejected")
    if response.status in (401, 403):
        raise DiscoveryError(f"ARM GET denied (HTTP {response.status})")
    if response.status == 404:
        return None
    if response.status != 200:
        raise DiscoveryError("ARM GET returned an unexpected status")
    try:
        payload = strict_json(response.body)
    except (ValueError, TypeError):
        raise DiscoveryError("Malformed ARM response") from None
    if not isinstance(payload, dict):
        raise DiscoveryError("Malformed ARM response")
    return payload


def evidence(operation, projection, page=None):
    result = dict(projection, source_operation=operation, collected_at=datetime.now(timezone.utc).isoformat())
    if page is not None:
        result["page"] = page
    return dict(result, sha256=catalog_digest(result))


def continuation(link, initial, cursors):
    if not isinstance(link, str) or not link.isascii() or re.search(r"[\s\\#\x00-\x1f\x7f]", link):
        raise DiscoveryError("Invalid ARM continuation")
    if re.search(r"%(?![a-fA-F0-9]{2})", link):
        raise DiscoveryError("Invalid ARM continuation encoding")
    try:
        parts = urlsplit(link)
        pairs = parse_qsl(parts.query, strict_parsing=True, max_num_fields=2, errors="strict")
        query = dict(pairs)
    except ValueError:
        raise DiscoveryError("Invalid ARM continuation") from None
    if (parts.scheme, parts.netloc, parts.path) != ("https", "management.azure.com", urlsplit(initial).path):
        raise DiscoveryError("ARM continuation left the approved subscription endpoint")
    if len(pairs) != 2 or query.keys() != {"api-version", "$skiptoken"} or query["api-version"] != "2023-05-01":
        raise DiscoveryError("ARM continuation query is outside the approved contract")
    cursor = query["$skiptoken"]
    if not cursor or not cursor.isascii() or re.search(r"[\s\x00-\x1f\x7f]", cursor):
        raise DiscoveryError("Invalid ARM continuation cursor")
    if cursor in cursors:
        raise DiscoveryError("ARM pagination loop")
    cursors.add(cursor)
    return link


def container_continuation(link, initial, cursors):
    if not isinstance(link, str) or not link.isascii() or re.search(r"[\s\\#\x00-\x1f\x7f]", link) or re.search(r"%(?![a-fA-F0-9]{2})", link):
        raise DiscoveryError("Invalid container continuation")
    try:
        parts = urlsplit(link)
        pairs = parse_qsl(parts.query, strict_parsing=True, max_num_fields=3, errors="strict")
        query = dict(pairs)
    except ValueError:
        raise DiscoveryError("Invalid container continuation") from None
    if (parts.scheme, parts.netloc, parts.path) != ("https", "management.azure.com", urlsplit(initial).path):
        raise DiscoveryError("Container continuation left the approved account endpoint")
    if (len(pairs) != len(query) or not {"api-version", "$skipToken"} <= query.keys()
            or query.keys() - {"api-version", "$skipToken", "$maxpagesize"}
            or query["api-version"] != "2023-05-01"
            or ("$maxpagesize" in query and not re.fullmatch(r"[1-9][0-9]{0,3}", query["$maxpagesize"]))):
        raise DiscoveryError("Container continuation query is outside the approved contract")
    cursor = query["$skipToken"]
    if not cursor or not cursor.isascii() or re.search(r"[\s\x00-\x1f\x7f]", cursor) or cursor in cursors:
        raise DiscoveryError("Invalid or repeated container cursor")
    cursors.add(cursor)
    return link


def project_account(row, subscription):
    if not isinstance(row, dict) or not all(isinstance(row.get(key), str)
                                           for key in ("id", "name", "type", "location")):
        raise DiscoveryError("Malformed ARM Storage account")
    match = ACCOUNT_ID.fullmatch(row["id"])
    if (not match or match[1].lower() != subscription or match[2].endswith(".") or match[3] != row["name"]
            or not re.fullmatch(ACCOUNT, row["name"])
            or row["type"].lower() != "microsoft.storage/storageaccounts"
            or not re.fullmatch(r"[a-zA-Z0-9]{1,64}", row["location"])):
        raise DiscoveryError("ARM Storage account metadata is outside the approved scope")
    return {"subscription_id": subscription, "resource_group": match[2], "account_name": row["name"],
            "resource_id": row["id"], "location": row["location"]}


def collect_storage_accounts(subscription, request, *, root=ROOT, max_pages=1000):
    operation = definitions(root)[OPERATION]
    if identifier_digest(subscription) not in operation["subscription_sha256"].values():
        raise DiscoveryError("Subscription is outside the discovery allowlist")
    subscription = subscription.lower()
    initial = operation["uri_template"].format(subscriptionId=subscription)
    url, page = initial, 1
    cursors, accounts, pages = set(), set(), []
    while True:
        if page > max_pages:
            raise DiscoveryError("ARM pagination limit exceeded")
        payload = read_metadata(request, operation, url)
        if payload is None or not isinstance(payload.get("value"), list):
            raise DiscoveryError("Malformed ARM Storage inventory")
        projected = [project_account(row, subscription) for row in payload["value"]]
        for account in projected:
            name = account["account_name"]
            if name in accounts:
                raise DiscoveryError("Duplicate ARM Storage account name")
            accounts.add(name)
        pages.append(evidence(OPERATION, {"subscription_id": subscription, "accounts": projected}, page))
        if payload.get("nextLink") is None:
            return pages
        url = continuation(payload["nextLink"], initial, cursors)
        page += 1


def verified_account_inventory(directory, config):
    """Load the exact completed, hash-pinned operation 34 inventory."""
    accounts = []
    for scope, expected_hash in INVENTORY_HASHES.items():
        subscription = config["subscriptions"][scope]
        path = directory / f"{config['collection_id']}-{subscription}-1.json"
        page = strict_json(path.read_bytes())
        projection = {key: value for key, value in page.items() if key != "sha256"}
        if (page.get("sha256") != expected_hash or catalog_digest(projection) != expected_hash
                or page.get("source_operation") != OPERATION or page.get("page") != 1
                or page.get("subscription_id") != subscription or not isinstance(page.get("accounts"), list)):
            raise DiscoveryError("Operation 34 evidence failed integrity verification")
        if len(page["accounts"]) != (8 if scope == "test" else 10):
            raise DiscoveryError("Operation 34 evidence has unexpected account count")
        for account in page["accounts"]:
            projected = project_account({"id": account["resource_id"], "name": account["account_name"],
                                         "type": "Microsoft.Storage/storageAccounts", "location": account["location"]}, subscription)
            if projected != account:
                raise DiscoveryError("Operation 34 account projection is inconsistent")
            accounts.append(account)
    if len({account["resource_id"].lower() for account in accounts}) != 18:
        raise DiscoveryError("Operation 34 account IDs are not unique")
    return accounts


def collect_blob_containers(account, request, *, max_pages=1000):
    operation = definitions(ROOT)[CONTAINER_OPERATION]
    account_id = account["resource_id"]
    if not ACCOUNT_ID.fullmatch(account_id):
        raise DiscoveryError("Invalid account scope")
    initial = operation["uri_template"].format(account_scope=account_id)
    url, ordinal, cursors, pages, seen = initial, 1, set(), [], set()
    while True:
        if ordinal > max_pages:
            raise DiscoveryError("Container pagination limit exceeded")
        payload = read_metadata(request, operation, url)
        if payload is None or not isinstance(payload.get("value"), list):
            raise DiscoveryError("Malformed container inventory")
        containers = []
        for item in payload["value"]:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise DiscoveryError("Malformed container metadata")
            name = item["name"]
            resource_id = account_id + "/blobServices/default/containers/" + name
            if ((name not in {"$root", "$web", "$logs"} and (not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{1,61})[a-z0-9]", name) or "--" in name))
                    or not isinstance(item.get("id"), str) or item["id"].lower() != resource_id.lower()
                    or str(item.get("type", "")).lower() != "microsoft.storage/storageaccounts/blobservices/containers"):
                raise DiscoveryError("Container metadata is outside the approved account")
            if name in seen:
                raise DiscoveryError("Duplicate container metadata")
            seen.add(name)
            containers.append({"name": name, "resource_id": item["id"]})
        pages.append(evidence(CONTAINER_OPERATION, {"account_id": account_id, "containers": containers}, ordinal))
        if payload.get("nextLink") is None:
            return pages
        url = container_continuation(payload["nextLink"], initial, cursors)
        ordinal += 1


def assess_candidate(scope, subscription, request, *, approved_config=None, root=ROOT):
    operations = definitions(root)
    discovery = operations[OPERATION]
    subscriptions = discovery["subscription_sha256"]
    if scope not in subscriptions or identifier_digest(subscription) != subscriptions[scope]:
        raise DiscoveryError("Scope is outside the discovery allowlist")
    subscription = subscription.lower()
    group, account, container = CANDIDATES[scope]
    result = {
        "scope": scope, "subscription_id": subscription, "resource_group": group,
        "account_name": account, "container_name": container, "classification": "UNKNOWN",
        "account_status": "NOT_VERIFIED", "container_status": "NOT_VERIFIED", "evidence": [],
    }
    try:
        pages = collect_storage_accounts(subscription, request, root=root)
    except DiscoveryError as error:
        return dict(result, collection_error=str(error))
    result["evidence"].extend(pages)
    result["classification"] = "HISTORICAL_ONLY"
    if not re.fullmatch(ACCOUNT, account):
        return dict(result, account_status="INVALID_ACCOUNT_NAME")
    matches = [row for page in pages for row in page["accounts"] if row["account_name"] == account]
    if not matches:
        return dict(result, account_status="NOT_FOUND")
    match = matches[0]
    if match["resource_group"].lower() != group.lower():
        return dict(result, classification="CONFLICTING", account_status="RESOURCE_GROUP_MISMATCH")
    result["account_status"] = "DISCOVERED"
    if approved_config is None:
        return result

    approved = prepare(approved_config, root)
    if ({key: identifier_digest(value) for key, value in approved["subscriptions"].items()} != subscriptions
            or identifier_digest(approved["collector"]["tenant_id"]) != discovery["tenant_sha256"]):
        raise DiscoveryError("Approved target configuration differs from the discovery tenant or subscriptions")
    coordinates = {
        tuple(target["backend"][field].lower() for field in BACKEND_FIELDS)
        for target in approved["targets"] if target["storage_scope"] == scope
    }
    if coordinates != {(group, account, container)}:
        return dict(result, classification="CONFLICTING")

    account_scope = match["resource_id"]
    container_scope = f"{account_scope}/blobServices/default/containers/{container}"
    for operation_id, field, resource_id in (
        ("storage_account", "account_scope", account_scope),
        ("container", "container_scope", container_scope),
    ):
        operation = operations[operation_id]
        url = operation["uri_template"].format(**{field: resource_id})
        try:
            payload = read_metadata(request, operation, url)
        except DiscoveryError as error:
            return dict(result, classification="UNKNOWN", collection_error=str(error))
        status = "NOT_FOUND" if payload is None else "VERIFIED"
        if payload is not None:
            identifier = payload.get("id")
            if not isinstance(identifier, str) or identifier.lower() != resource_id.lower():
                raise DiscoveryError("Exact ARM resource response does not match the requested ID")
        result["evidence"].append(evidence(operation_id, {
            "subscription_id": subscription, "resource_id": resource_id, "status": status,
        }))
        result[f"{operation_id.removeprefix('storage_')}_status"] = status
        if payload is None:
            return result
    return dict(result, classification="CONFIRMED")


def main():
    parser = argparse.ArgumentParser(description="Collect approved subscription Storage metadata")
    parser.add_argument("--subscription", required=True)
    parser.add_argument("--export-directory", type=Path, required=True)
    parser.add_argument("--collection-id", required=True)
    parser.add_argument("--operation", choices=(OPERATION, CONTAINER_OPERATION), default=OPERATION)
    parser.add_argument("--account-id")
    parser.add_argument("--operation-35-approved", action="store_true")
    options = parser.parse_args()
    try:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", options.collection_id):
            raise DiscoveryError("Invalid collection reference")
        directory = options.export_directory.resolve(strict=True)
        if not directory.is_dir() or directory.is_relative_to(ROOT.resolve()) or any((p / ".git").exists() for p in (directory, *directory.parents)):
            raise DiscoveryError("Evidence directory must be outside Git worktrees")
        protection = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(ROOT / "scripts" / "azure_evidence_protection.ps1"), "-Path", str(directory)], capture_output=True)
        if protection.returncode:
            raise DiscoveryError("Evidence directory encryption or access controls could not be verified")
        config = prepare(strict_json((directory / "discovery-collector-config.json").read_bytes()))
        if config.get("phase") != "subscription_storage_discovery" or Path(config["export_directory"]) != directory:
            raise DiscoveryError("Discovery configuration does not match the evidence directory")
        if config["collection_id"] != options.collection_id or options.subscription.lower() not in config["subscriptions"].values():
            raise DiscoveryError("Discovery parameters differ from the approved configuration")
        if options.operation == CONTAINER_OPERATION:
            if not options.operation_35_approved:
                raise DiscoveryError("Separate live approval for operation 35 is required")
            accounts = verified_account_inventory(directory, config)
            matches = [row for row in accounts if row["resource_id"].lower() == (options.account_id or "").lower()
                       and row["subscription_id"] == options.subscription.lower()]
            if len(matches) != 1:
                raise DiscoveryError("Account is outside the verified operation 34 inventory")
        elif options.account_id or options.operation_35_approved:
            raise DiscoveryError("Unexpected container discovery arguments")
        operation = definitions(ROOT)[OPERATION]
        if identifier_digest(options.subscription) not in operation["subscription_sha256"].values():
            raise DiscoveryError("Subscription is outside the discovery allowlist")
        result = subprocess.run(["az.cmd", "account", "get-access-token", "--resource", "https://management.azure.com/", "--output", "json", "--only-show-errors"], capture_output=True, check=True)
        credentials = strict_json(result.stdout)
        if identifier_digest(credentials["tenant"]) != operation["tenant_sha256"]:
            raise DiscoveryError("Authenticated tenant does not match the manifest")
        identity = subprocess.run(["az.cmd", "ad", "signed-in-user", "show", "--query", "id", "--output", "tsv", "--only-show-errors"], capture_output=True, check=True)
        if identity.stdout.decode("ascii").strip().lower() != config["collector"]["object_id"]:
            raise DiscoveryError("Authenticated collector differs from the approved configuration")
        if options.operation == CONTAINER_OPERATION:
            account = matches[0]
            request = https_transport(credentials["accessToken"], options.subscription, account_scope=account["resource_id"])
            pages = collect_blob_containers(account, request)
        else:
            pages = collect_storage_accounts(options.subscription, https_transport(credentials["accessToken"], options.subscription))
        for page in pages:
            filename = (f"{options.collection_id}-{options.subscription.lower()}-{page['page']}.json" if options.operation == OPERATION
                        else f"{options.collection_id}-containers-{matches[0]['account_name']}-{page['page']}.json")
            with (directory / filename).open("x", encoding="utf-8") as output:
                json.dump(page, output, sort_keys=True)
        print(json.dumps(pages))
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"Discovery failed: {type(error).__name__}: {error if isinstance(error, DiscoveryError) else 'local or authentication error'}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
