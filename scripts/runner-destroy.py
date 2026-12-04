#!/usr/bin/env python3
"""Execute a saved Platform Ops plan using the separate destroy identity."""

import fnmatch
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "modules/services/github-runners/runtime"))

from administration import authorize_destroy, execute_destroy, plan_digest
from deployment_contract import runner_config_path
from scope_values import load_scope
from runner_lifecycle import DrainObservation, drain_confirmed

SETTINGS = {
    "RUNNER_RESOURCE_GROUP_ID", "RUNNER_VMSS_ID", "RUNNER_ADMIN_STATE_TABLE_URL", "RUNNER_POOL_LEASE_URL",
    "RUNNER_OPERATOR_OBJECT_ID", "RUNNER_DESTROY_APP_KEY_SECRET_ID", "RUNNER_GITHUB_APP_ID",
    "RUNNER_INSTALLATION_ID", "RUNNER_GITHUB_ORG", "RUNNER_GITHUB_REPOSITORY", "RUNNER_GROUP_ID",
    "RUNNER_WEBHOOK_PARK_URL", "RUNNER_CURRENT_WEBHOOK_URL",
}


def checked(command, *, stdin=None):
    result = subprocess.run(command, input=stdin, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"{command[0]} {command[1]} failed")
    return result.stdout


def az(*args):
    return json.loads(checked(["az", *args, "-o", "json"]))


def audit_operator(group, *, after_destroy=False):
    principal = os.environ["RUNNER_OPERATOR_OBJECT_ID"]
    forbidden = (
        "microsoft.authorization/roleassignments/write", "microsoft.authorization/roleassignments/delete",
        "microsoft.authorization/roledefinitions/write", "microsoft.authorization/locks/write",
        "microsoft.authorization/locks/delete", "microsoft.resources/subscriptions/resourcegroups/delete",
        "microsoft.compute/virtualmachinescalesets/delete", "microsoft.compute/virtualmachinescalesets/delete/action",
        "microsoft.compute/virtualmachinescalesets/virtualmachines/delete",
    )
    role_ids = set()
    scopes = (group.rsplit("/resourcegroups/", 1)[0],) if after_destroy else (group, os.environ["RUNNER_VMSS_ID"])
    for scope in scopes:
        assignments = az("role", "assignment", "list", "--assignee", principal,
                         "--scope", scope, "--include-inherited", "--include-groups", "--all")
        role_ids.update(assignment["roleDefinitionId"] for assignment in assignments)
    if not role_ids:
        raise RuntimeError("Regular OIDC role assignments could not be verified")
    for role_id in role_ids:
        definition = az("rest", "--method", "get",
                        "--url", f"https://management.azure.com{role_id}?api-version=2022-04-01")
        for permission in definition["properties"]["permissions"]:
            for action in forbidden:
                if any(fnmatch.fnmatchcase(action, value.lower()) for value in permission["actions"]) and not any(
                    fnmatch.fnmatchcase(action, value.lower()) for value in permission.get("notActions", [])
                ):
                    raise RuntimeError(f"Regular OIDC identity can perform {action}")


def park_webhook(app_token, *, verify_only=False):
    import requests

    park = os.environ["RUNNER_WEBHOOK_PARK_URL"]
    target = urlsplit(park)
    if target.scheme != "https" or not target.hostname or target.username or target.password:
        raise ValueError("Expected an approved HTTPS webhook parking endpoint")
    endpoint = "https://api.github.com/app/hook/config"
    headers = {"Authorization": "Bearer " + app_token(),
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}

    def call(method, **kwargs):
        response = requests.request(method, endpoint, headers=headers, allow_redirects=False, timeout=15, **kwargs)
        if response.status_code != 200:
            raise RuntimeError("GitHub App webhook operation failed")
        return response.json()

    current = call("GET")["url"]
    if current not in {park, os.environ["RUNNER_CURRENT_WEBHOOK_URL"]} or park == os.environ["RUNNER_CURRENT_WEBHOOK_URL"]:
        raise RuntimeError("GitHub App webhook does not belong to this pool")
    if not verify_only and current != park and call("PATCH", json={"url": park, "insecure_ssl": "0"})["url"] != park:
        raise RuntimeError("GitHub App webhook parking was not confirmed")


def main(plan):
    from azure.data.tables import TableClient
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobClient
    from azure_runtime import AzureVMSS
    from github_api import GithubRunnerAPI, InstallationToken
    from pool_store import PoolStore

    settings = json.loads(os.environ["RUNNER_DESTROY_SETTINGS"])
    if set(settings) != SETTINGS or not all(isinstance(value, str) and value for value in settings.values()):
        raise ValueError("Invalid destroy environment configuration")
    os.environ.update(settings)
    scope = os.environ["RUNNER_SCOPE"]
    if scope not in {"test", "prod"}:
        raise ValueError("Invalid runner environment")
    config = runner_config_path(scope, root=ROOT, instance=os.environ.get("RUNNER_INSTANCE"))
    checked(["yq", "-e", ".platform_ops.github_vmss_runners.enabled == false", str(config)])
    runners = load_scope(ROOT, scope, require_values=True, domain="services")["platform_ops"]["github_vmss_runners"]
    for instance, runner in runners.items():
        if instance != os.environ["RUNNER_INSTANCE"] and runner.get("enabled"):
            app_id = runner.get("runtime_app_settings", {}).get("RUNNER_GITHUB_APP_ID")
            if not app_id or str(app_id) == os.environ["RUNNER_GITHUB_APP_ID"]:
                raise ValueError("Cannot park a webhook used by another enabled runner pool")
    signed_in = az("account", "show")
    if signed_in["user"]["name"].lower() != os.environ["ARM_CLIENT_ID"].lower():
        raise RuntimeError("Current Azure identity does not match the destroy OIDC client")
    credential = AzureCliCredential()
    jwt_payload = credential.get_token("https://management.azure.com/.default").token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(jwt_payload + "=" * (-len(jwt_payload) % 4)))
    if claims["oid"].lower() == os.environ["RUNNER_OPERATOR_OBJECT_ID"].lower():
        raise RuntimeError("Regular Terraform OIDC must not execute a runner destroy")
    group = os.environ["RUNNER_RESOURCE_GROUP_ID"].lower()
    vmss = os.environ["RUNNER_VMSS_ID"]
    if vmss.lower().rsplit("/providers/", 1)[0] != group:
        raise ValueError("VMSS is outside the dedicated group")
    if group.split("/")[2] != os.environ["ARM_SUBSCRIPTION_ID"].lower() or signed_in["id"].lower() != group.split("/")[2]:
        raise RuntimeError("The dedicated group belongs to a different subscription")
    table_url = os.environ["RUNNER_ADMIN_STATE_TABLE_URL"]
    blob_url = os.environ["RUNNER_POOL_LEASE_URL"]
    for endpoint, service in ((table_url, "table"), (blob_url, "blob")):
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or not url.hostname.endswith(f".{service}.core.windows.net")
            or url.username or url.password or url.query or url.fragment or url.port):
            raise ValueError("Expected an Azure Storage HTTPS URL without credentials")
    storage = az("storage", "account", "list", "--resource-group", group.rsplit("/", 1)[1],
                 "--subscription", group.split("/")[2])
    for endpoint in (table_url, blob_url):
        if any(urlsplit(endpoint).hostname in {
            urlsplit(url).hostname for url in account["primaryEndpoints"].values() if url
        } for account in storage):
            raise RuntimeError("Destroy journal and lease must survive deletion of the runner group")
    table = TableClient.from_table_url(table_url, credential=credential)
    store = PoolStore(table, BlobClient.from_blob_url(blob_url, credential=credential), vmss.rsplit("/", 1)[1])
    azure = AzureVMSS(credential, vmss)
    key = az("keyvault", "secret", "show", "--id", os.environ["RUNNER_DESTROY_APP_KEY_SECRET_ID"])["value"]
    installation = InstallationToken(os.environ["RUNNER_GITHUB_APP_ID"], os.environ["RUNNER_INSTALLATION_ID"], key)
    github = GithubRunnerAPI(os.environ["RUNNER_GITHUB_ORG"], os.environ["RUNNER_GITHUB_REPOSITORY"],
                             os.environ["RUNNER_GROUP_ID"], installation,
                             pool_label="pool-" + os.environ["RUNNER_INSTANCE"].replace("/", "-"))
    terraform = ["terraform", f"-chdir={ROOT / 'stacks/services'}"]

    def group_absent():
        return checked(["az", "group", "exists", "--name", group.rsplit("/", 1)[1],
                        "--subscription", group.split("/")[2], "-o", "tsv"]).strip() == "false"
    def existing_group_resources():
        return {item["id"].lower() for item in az("resource", "list", "--resource-group",
                                                  group.rsplit("/", 1)[1], "--subscription", group.split("/")[2])}

    def observe():
        capacity, instances = azure.snapshot()
        return DrainObservation(capacity, len(instances), int(not azure.provisioning_idle()),
                                True, 0, github.group_runner_count())

    pool = store.get_pool()
    if pool.state != "drained" or pool.suspension_requested or not drain_confirmed(observe()):
        raise RuntimeError("Pool must be durably drained and empty")
    audit_operator(group)
    park_webhook(installation.app_jwt, verify_only=True)
    if plan is None:
        return
    plan_json = checked([*terraform, "show", "-json", str(plan)])
    planned = set(json.loads(checked([sys.executable, str(ROOT / "scripts/guard-runner-plan.py"),
                                      "--destroy-group-id", group], stdin=plan_json)))
    if vmss.lower() not in planned:
        raise RuntimeError("Saved plan does not contain the drained VMSS")

    def apply(saved):
        owned = set(planned)
        for resource_id in planned:
            if "/providers/microsoft.storage/storageaccounts/" in resource_id and resource_id.count("/") == 8:
                owned.add(resource_id + "/tableservices/default/tables/runnerreceipts")
            if "/providers/microsoft.network/privateendpoints/" in resource_id:
                endpoint = az("network", "private-endpoint", "show", "--ids", resource_id)
                owned.update(nic["id"].lower() for nic in endpoint.get("networkInterfaces", [])
                             if nic["id"].lower().startswith(group + "/providers/microsoft.network/networkinterfaces/"))
        if existing_group_resources() - owned:
            raise RuntimeError("The dedicated resource group contains unplanned resources")
        audit_operator(group)
        # Terraform removes the lock first through its dependency graph.
        # Apply the same reviewed file and leave Terraform's state lock enabled.
        checked([*terraform, "apply", "-input=false", "-lock-timeout=120s", saved.name])
        park_webhook(installation.app_jwt)

    def verify():
        audit_operator(group, after_destroy=True)
        return group_absent() and github.group_runner_count() == 0

    with plan.open("rb") as saved:
        if audit_path := os.environ.get("RUNNER_AUDIT_PLAN_FILE"):
            Path(audit_path).write_text(plan_digest(saved), encoding="ascii")
            checked([sys.executable, str(ROOT / "scripts/runner-admin-audit.py"), "plan", "validated"])
        authorize_destroy(store, observe, saved)
        execute_destroy(store, observe, saved, apply, verify)


if __name__ == "__main__":
    raise SystemExit("Runner state writes are blocked pending coordinated privileged migration.")
    try:
        main(None if sys.argv[1] == "--check" else Path(sys.argv[1]).resolve(strict=True))
    except Exception as exc:
        # Never print upstream response bodies, plan JSON or app credentials.
        print(f"Runner destroy stopped ({type(exc).__name__}). Inspect the protected admin context.", file=sys.stderr)
        sys.exit(1)
