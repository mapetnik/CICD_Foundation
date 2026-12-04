"""Provision, publish and open a freshly approved pool."""

from hashlib import sha256
import base64
import json
import os
from pathlib import Path
import re
import runpy
import sys


SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
guard = runpy.run_path(str(SCRIPTS / "guard-runner-plan.py"))
helpers = runpy.run_path(str(SCRIPTS / "runner-destroy.py"))
checked, az, audit_operator = (helpers[key] for key in ("checked", "az", "audit_operator"))
package = runpy.run_path(str(SCRIPTS / "package-runner-runtime.py"))["package"]
APP_ROLES = {"ingress", "control", "reaper"}


def validate_plan(plan, group):
    if (not str(plan.get("format_version", "")).startswith("1.") or plan.get("errored")
            or plan.get("complete") is False or plan.get("resource_drift")):
        raise ValueError("Incomplete runner initialization plan")
    types, roles = set(), set()
    for resource in plan["resource_changes"]:
        change = resource["change"]
        actions = change["actions"]
        if resource.get("previous_address") or resource.get("deposed") or change.get("importing"):
            raise ValueError("Moves, imports and deposed resources are prohibited")
        if resource["mode"] == "data" and actions in (["read"], ["no-op"]):
            continue
        dedicated = guard["runner_address"](resource["address"])
        if not dedicated and actions == ["no-op"]:
            continue
        if not dedicated or resource["type"] not in guard["RUNNER_TYPES"] or actions not in (["create"], ["no-op"]):
            raise ValueError(f"Unexpected initialization change: {resource['address']}")
        types.add(resource["type"])
        if resource["type"] == "azurerm_resource_group" and change["after"]["name"].lower() != group:
            raise ValueError("Unexpected resource group")
        if resource["type"] == "azurerm_linux_virtual_machine_scale_set" and change["after"]["instances"] != 0:
            raise ValueError("Expected an empty scale set")
        if resource["type"] == "azurerm_function_app_flex_consumption":
            role = resource["index"]
            if (change["after"]["public_network_access_enabled"] is not (role == "ingress")
                    or change["after"]["storage_authentication_type"] != "SystemAssignedIdentity"
                    or change["after"]["webdeploy_publish_basic_authentication_enabled"] is not False):
                raise ValueError("Unexpected Function access or deployment authentication")
            roles.add(role)
        if resource["type"] == "azurerm_management_lock" and change["after"]["lock_level"] != "CanNotDelete":
            raise ValueError("Expected the initial deletion protection lock")
        if resource["type"] == "azurerm_storage_account" and (
            change["after"]["public_network_access_enabled"] is not False
            or change["after"]["shared_access_key_enabled"] is not False
        ):
            raise ValueError("Expected a private, keyless deployment account")
    if roles != APP_ROLES or not guard["ROOT_RUNNER_TYPES"] | {
        "azurerm_linux_virtual_machine_scale_set", "azurerm_storage_account",
        "azurerm_resource_group_template_deployment",
    } <= types:
        raise ValueError("Incomplete dedicated runner graph")
    for key, change in plan.get("output_changes", {}).items():
        if change["actions"] != ["no-op"] and key not in {
            "github_runner_function_principal_ids", "github_runner_deployment_targets", "github_runner_control_pools",
        }:
            raise ValueError(f"Unrelated Terraform output: {key}")


def initialize(*, plan, verify_plan, build, apply, grant, publish, verify, open_pool):
    saved = plan()
    verify_plan(saved)
    bundle = build()
    apply(saved)
    grant()
    publish(bundle)
    verify()
    open_pool()


def grant_role(scope, principal, role):
    def present():
        return az("role", "assignment", "list", "--scope", scope, "--all",
                  "--query", "[].{scope:scope,principalId:principalId,roleDefinitionId:roleDefinitionId}")

    def matches(entry):
        return (entry["scope"].lower() == scope.lower() and entry["principalId"].lower() == principal.lower()
                and entry["roleDefinitionId"].rsplit("/", 1)[-1].lower() == role.lower())

    if not any(map(matches, present())):
        az("role", "assignment", "create", "--scope", scope, "--role", role,
           "--assignee-object-id", principal, "--assignee-principal-type", "ServicePrincipal")
    if not any(map(matches, present())):
        raise RuntimeError("Runtime assignment could not be verified")


def main(plan, bundle):
    from azure.core.exceptions import ResourceNotFoundError
    from azure.data.tables import TableClient
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobClient
    from cryptography.x509 import load_pem_x509_certificates
    from azure_runtime import AzureVMSS, RuntimeStore
    from github_api import GithubRunnerAPI, InstallationToken
    from uuid import UUID
    from urllib.parse import urlsplit

    settings = json.loads(os.environ["RUNNER_INITIALIZE_SETTINGS"])
    if set(settings) != {
        "group", "operator_object_id", "compute_role_ids", "journal_table_id", "lease_container_id",
        "logs_dcr_id", "secrets", "imds_signer_bundle_sha256",
    } or set(settings["compute_role_ids"]) != {"control", "reaper"} or set(settings["secrets"]) != {"vault_id", "app_key_uri"}:
        raise ValueError("Unexpected initialize settings")
    scope = os.environ["RUNNER_SCOPE"]
    if scope not in {"test", "prod"}:
        raise ValueError("Expected test or prod")
    subscription = str(UUID(os.environ["ARM_SUBSCRIPTION_ID"]))
    account = az("account", "show")
    if (account["id"].lower() != subscription or account["tenantId"].lower() != os.environ["ARM_TENANT_ID"].lower()
            or account["user"]["name"].lower() != os.environ["ARM_CLIENT_ID"].lower()
            or account["user"]["type"] != "servicePrincipal"):
        raise ValueError("Unexpected provisioning identity")
    group = settings["group"].lower()
    if not group.endswith("-github-runners") or not group.replace("-", "").isalnum():
        raise ValueError("Invalid dedicated group")
    group_id = f"/subscriptions/{subscription}/resourcegroups/{group}"
    operator = str(UUID(settings["operator_object_id"]))
    os.environ["RUNNER_OPERATOR_OBJECT_ID"] = operator
    document = json.loads(os.environ["TF_VAR_resolved_scope_json"])
    instance = os.environ["RUNNER_INSTANCE"]
    config = document["platform_ops"]["github_vmss_runners"][instance]
    global_config = document["global"]
    if (config["enabled"] is not True or str(UUID(global_config["subscription_id"])) != subscription
            or str(UUID(global_config["tenant_id"])) != account["tenantId"].lower()):
        raise ValueError("Runner configuration is disabled or targets another account")
    runtime = config["runtime_app_settings"]
    signers = base64.b64decode(os.environ["RUNNER_IMDS_SIGNER_BUNDLE_B64"], validate=True)
    public_certificates = re.fullmatch(
        rb"(?:\s*-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----)+\s*", signers,
    )
    if (runtime["RUNNER_IMDS_SIGNER_BUNDLE"] != "/home/site/wwwroot/azure-imds-signers.pem"
            or len(signers) > 64 * 1024 or sha256(signers).hexdigest() != settings["imds_signer_bundle_sha256"]
            or not public_certificates or not load_pem_x509_certificates(signers)):
        raise ValueError("Expected a pinned public IMDS signer bundle")
    for setting, scope_key, service, arm_type in (
        ("RUNNER_ADMIN_STATE_TABLE_URL", "journal_table_id", "table", "tableServices/default/tables"),
        ("RUNNER_POOL_LEASE_URL", "lease_container_id", "blob", "blobServices/default/containers"),
    ):
        target = re.fullmatch(
            rf"/subscriptions/[0-9a-f-]+/resourceGroups/[^/]+/providers/Microsoft.Storage/storageAccounts/([a-z0-9]+)/{arm_type}/([^/]+)",
            settings[scope_key], re.IGNORECASE,
        )
        endpoint = urlsplit(runtime[setting])
        if (not target or settings[scope_key].lower().startswith(group_id + "/")
                or endpoint.scheme != "https" or endpoint.netloc != f"{target[1]}.{service}.core.windows.net"
                or endpoint.query or endpoint.fragment or endpoint.path.strip("/").split("/")[0] != target[2]
                or (service == "table" and endpoint.path != "/" + target[2])):
            raise ValueError("External storage scope does not match the configured journal or lease")
    credential = AzureCliCredential()
    payload = credential.get_token("https://management.azure.com/.default").token.split(".")[1]
    principal = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["oid"].lower()
    if principal in {operator, runtime["RUNNER_ADMIN_PRINCIPAL_ID"].lower()}:
        raise ValueError("Provisioning identity must be separate")
    audit_operator(group_id, after_destroy=True)
    secrets = settings["secrets"]
    if not re.fullmatch(r"/subscriptions/[0-9a-f-]+/resourceGroups/[^/]+/providers/Microsoft.KeyVault/vaults/[a-z0-9-]+",
                        secrets["vault_id"], re.IGNORECASE):
        raise ValueError("Expected a Key Vault scope")
    secondary_key_uri = config["github"].get("secondary_signing_key_secret_uri")
    secondary_webhook_uri = config["github"].get("webhook_secondary_secret_uri")
    references = [(runtime["RUNNER_GITHUB_APP_KEY"], secrets["app_key_uri"]),
                  (None, config["github"]["webhook_secret_uri"])]
    references.extend((None, uri) for uri in (secondary_key_uri, secondary_webhook_uri) if uri)
    for key, url in references:
        vault_host = re.escape(secrets["vault_id"].rsplit("/", 1)[-1]) + r"\.vault\.azure\.net"
        if ((key is not None and key != f"@Microsoft.KeyVault(SecretUri={url})")
                or not re.fullmatch(rf"https://{vault_host}/secrets/[a-zA-Z0-9-]+(?:/[a-zA-Z0-9]+)?", url)):
            raise ValueError("Secret references do not match the approved Key Vault")
    dcr = settings["logs_dcr_id"]
    if (not re.fullmatch(r"/subscriptions/[0-9a-f-]+/resourceGroups/[^/]+/providers/Microsoft.Insights/dataCollectionRules/[^/]+",
                         dcr, re.IGNORECASE) or dcr.lower().startswith(group_id + "/")):
        raise ValueError("Expected an external Logs Ingestion DCR scope")
    immutable_id = az("rest", "--method", "get",
                      "--url", f"https://management.azure.com{dcr}?api-version=2023-03-11")["properties"]["immutableId"]
    ingest = urlsplit(runtime["RUNNER_LOGS_INGESTION_URL"])
    if (ingest.scheme != "https" or not ingest.netloc.endswith(".ingest.monitor.azure.com")
            or ingest.netloc != ingest.hostname or not ingest.path.startswith(f"/dataCollectionRules/{immutable_id}/streams/")):
        raise ValueError("Logs Ingestion URL does not match the approved DCR")
    key = az("keyvault", "secret", "show", "--id", secrets["app_key_uri"])["value"]
    github = GithubRunnerAPI(runtime["RUNNER_GITHUB_ORG"], runtime["RUNNER_GITHUB_REPOSITORY"],
                             runtime["RUNNER_GROUP_ID"], InstallationToken(
                                 runtime["RUNNER_GITHUB_APP_ID"], config["github"]["installation_id"], key),
                             pool_label="pool-" + instance.replace("/", "-"))
    table = TableClient.from_table_url(runtime["RUNNER_ADMIN_STATE_TABLE_URL"], credential=credential)
    lease = BlobClient.from_blob_url(runtime["RUNNER_POOL_LEASE_URL"], credential=credential)
    next(iter(table.list_entities(results_per_page=1)), None)
    lease.get_blob_properties()
    if github.group_runner_count():
        raise RuntimeError("The GitHub runner group must be empty before provisioning")
    terraform = ["terraform", "-chdir=stacks/services"]
    targets = {}
    roles = settings["compute_role_ids"]
    plan_digest = None
    expected = json.loads((ROOT / "bootstrap/runner-runtime-roles.json").read_text(encoding="utf-8"))
    for role, name in (("control", "Runner-Control"), ("reaper", "Reaper")):
        role_id = str(UUID(roles[role]))
        definition = az("rest", "--method", "get", "--url",
                        f"https://management.azure.com/subscriptions/{subscription}/providers/"
                        f"Microsoft.Authorization/roleDefinitions/{role_id}?api-version=2022-04-01")["properties"]
        permissions = definition["permissions"]
        if (definition["type"] != "CustomRole" or len(permissions) != 1
                or set(map(str.lower, permissions[0]["actions"])) != set(map(str.lower, expected[name]))
                or any(permissions[0].get(field) for field in ("dataActions", "notDataActions", "notActions"))):
            raise ValueError("Runtime Compute role does not match its approved definition")

    def make_plan():
        checked([*terraform, "plan", "-input=false", "-lock-timeout=120s",
                 f"-var=environment={scope}", f"-out={plan}"])
        return plan

    def verify_plan(saved):
        nonlocal plan_digest
        plan_digest = sha256(saved.read_bytes()).hexdigest()
        model = json.loads(checked([*terraform, "show", "-json", str(saved)]))
        validate_plan(model, group)
        if audit_path := os.environ.get("RUNNER_AUDIT_PLAN_FILE"):
            Path(audit_path).write_text(plan_digest, encoding="ascii")
            checked([sys.executable, str(SCRIPTS / "runner-admin-audit.py"), "plan", "validated"])
        scale_set = next(item["change"]["after"]["name"] for item in model["resource_changes"]
                         if item["type"] == "azurerm_linux_virtual_machine_scale_set"
                         and guard["runner_address"](item["address"]))
        try:
            table.get_entity(scale_set, "admission")
        except ResourceNotFoundError:
            return
        raise RuntimeError("The external journal already contains a pool; use the authorized recovery procedure")

    def apply(saved):
        if sha256(saved.read_bytes()).hexdigest() != plan_digest:
            raise RuntimeError("Terraform saved-plan integrity check failed")
        checked([*terraform, "apply", "-input=false", "-lock-timeout=120s", str(saved)])
        targets.update(json.loads(checked([*terraform, "output", "-json", "github_runner_deployment_targets"]))[instance])
        targets["principals"] = json.loads(checked([*terraform, "output", "-json", "github_runner_function_principal_ids"]))[instance]
        if (set(targets["apps"]) != APP_ROLES or set(targets["principals"]) != APP_ROLES
                or len(set(targets["principals"].values())) != len(APP_ROLES)
                or any(not targets[name].lower().startswith(group_id + "/providers/")
                       for name in ("vmss_id", "storage_id"))):
            raise ValueError("Unexpected deployment targets")
        if any(urlsplit(url).hostname.split(".")[0] == targets["storage_id"].rsplit("/", 1)[1]
               for url in (runtime["RUNNER_ADMIN_STATE_TABLE_URL"], runtime["RUNNER_POOL_LEASE_URL"])):
            raise ValueError("Pool journal and lease must be external")

    def grant():
        for role, object_id in targets["principals"].items():
            for data_role in ("Storage Blob Data Owner", "Storage Queue Data Contributor", "Storage Table Data Contributor"):
                role_id = az("role", "definition", "list", "--name", data_role, "--scope", targets["storage_id"])[0]["name"]
                grant_role(targets["storage_id"], object_id, role_id)
            external_roles = [("Key Vault Secrets User", secrets["vault_id"] + "/secrets/" +
                               (config["github"]["webhook_secret_uri"] if role == "ingress" else secrets["app_key_uri"]).split("/")[4])]
            secondary_uri = secondary_webhook_uri if role == "ingress" else secondary_key_uri
            if secondary_uri:
                external_roles.append(("Key Vault Secrets User", secrets["vault_id"] + "/secrets/" +
                                       secondary_uri.split("/")[4]))
            if role != "ingress":
                grant_role(targets["vmss_id"], object_id, str(UUID(roles[role])))
                external_roles += [("Storage Table Data Contributor", settings["journal_table_id"]),
                                   ("Storage Blob Data Contributor", settings["lease_container_id"])]
            if role == "control":
                external_roles.append(("Monitoring Metrics Publisher", settings["logs_dcr_id"]))
            for name, target in external_roles:
                role_id = az("role", "definition", "list", "--name", name, "--scope", target)[0]["name"]
                grant_role(target, object_id, role_id)

    def publish(digest):
        for role in ("ingress", "reaper", "control"):
            if sha256(bundle.read_bytes()).hexdigest() != digest:
                raise RuntimeError("Runtime package integrity check failed")
            checked(["az", "functionapp", "deployment", "source", "config-zip", "--subscription", subscription,
                     "--resource-group", group, "--name", targets["apps"][role], "--src", str(bundle),
                     "--build-remote", "true", "--output", "none"])
            functions = az("functionapp", "function", "list", "--subscription", subscription,
                           "--resource-group", group, "--name", targets["apps"][role])
            required = {"ingress": "webhook", "reaper": "reconcile_pool", "control": "private_bootstrap"}
            if not any(item["name"].rsplit("/", 1)[-1] == required[role] for item in functions):
                raise RuntimeError("Expected Function trigger was not published")
        print(f"Flex OneDeploy source SHA-256: {digest}")

    def verify():
        os.environ["RUNNER_VMSS_ID"] = targets["vmss_id"]
        audit_operator(group_id)
        locks = az("lock", "list", "--resource-group", group, "--subscription", subscription)
        if not any(lock["level"] == "CanNotDelete" and lock["name"] == "runner-pool-drain-required"
                   and lock["id"].lower().startswith(group_id + "/providers/microsoft.authorization/locks/")
                   for lock in locks):
            raise RuntimeError("Runner protection lock could not be verified")

    def open_pool():
        vmss = AzureVMSS(credential, targets["vmss_id"])
        store = RuntimeStore(table, lease, targets["vmss_id"].rsplit("/", 1)[1], admission_table=table)
        with store.pool_lease() as require_current:
            capacity, instances = vmss.snapshot()
            if capacity or instances or not vmss.provisioning_idle() or github.group_runner_count():
                raise RuntimeError("Pool must be empty before initializing admission")
            require_current()
            suspended = config["suspend_compute"]
            state = store.initialize(suspended)
            if state.state != ("drained" if suspended else "active") or state.suspension_requested != suspended:
                raise RuntimeError("Existing journal does not match the initial state")

    initialize(plan=make_plan, verify_plan=verify_plan,
        build=lambda: package(ROOT / "modules/services/github-runners/runtime", bundle, signers),
        apply=apply, grant=grant, publish=publish, verify=verify, open_pool=open_pool)


if __name__ == "__main__":
    raise SystemExit("Runner state writes are blocked pending coordinated privileged migration.")
    try:
        main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    except Exception as exc:
        print(f"Runner initialization stopped ({type(exc).__name__}). See the protected admin context.", file=sys.stderr)
        sys.exit(1)
