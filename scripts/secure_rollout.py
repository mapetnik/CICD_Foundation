"""Produce or consume an attested saved Terraform plan."""

import argparse
import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

import hcl2

from deployment_contract import STACKS, TERRAFORM_VERSION, binding, check_terraform, environment_registry, workflow_environment
from plan_manifest import IDENTIFIERS, check_backend, digest, strict_json, validate_manifest
from state_integrity_guard import require_apply_controls
from resolve_deploy_targets import resolve
from saved_plan_backend import verify_backend_metadata, verify_saved_backend
from scope_values import ROOT, load_scope, security_gate
from state_fingerprint import require_same_snapshot, snapshot
from state_writer_inventory import require_coordinated_writers


def command(arguments, *, allowed=(0,), env=None, data=None, cwd=None):
    result = subprocess.run(arguments, capture_output=True, check=False, env=env, input=data, cwd=cwd)
    if result.returncode not in allowed:
        raise ValueError(f"{arguments[0]} operation failed ({result.returncode})")
    return result


def require_aib_identity_plan(model, targets):
    """Permit only identity creation in the staged Image Builder plan."""
    allowed = {target.removeprefix("-target=") for target in targets}
    if not allowed or any(not address.startswith('azurerm_user_assigned_identity.image_builder[') for address in allowed):
        raise ValueError("Invalid Image Builder identity targets")
    if model.get("errored") or model.get("resource_drift"):
        raise ValueError("Image Builder identity plan contains errors or drift")
    for resource in model.get("resource_changes", []):
        actions = resource["change"]["actions"]
        if actions == ["no-op"] or (resource.get("mode") == "data" and actions == ["read"]):
            continue
        if (resource.get("mode") != "managed" or resource.get("address") not in allowed
                or actions != ["create"] or resource.get("previous_address") or resource.get("deposed")
                or resource["change"].get("importing")):
            raise ValueError("Image Builder identity stage permits only new identities")


def require_endpoint_migration_guard(model, config=None, graph=command):
    """Reject legacy transitions and creates that would duplicate existing Graph policies."""
    legacy = [
        item for item in model.get("resource_changes", [])
        if item.get("address", "").startswith("module.intune.null_resource.intune_config")
        and "delete" in item["change"]["actions"]
    ]
    native_creates = [
        item for item in model.get("resource_changes", [])
        if item.get("address", "").startswith("module.intune.msgraph_resource.intune_config")
        and "create" in item["change"]["actions"]
    ]
    if legacy and native_creates:
        raise ValueError("Endpoint migration requires reviewed Graph imports before the saved plan is produced")
    if native_creates and config is not None:
        endpoints = {
            "compliance-w11": ("deviceManagement/deviceCompliancePolicies", "Compliance - Windows 11 Baseline"),
            "update-ring-w365": ("deviceManagement/deviceConfigurations", "Update Ring - Windows 365 Cloud PCs"),
            "security-baseline": ("deviceManagement/groupPolicyConfigurations", "Security Baseline - OS Hardening"),
            "w365-provisioning": ("deviceManagement/virtualEndpoint/provisioningPolicies", "W365 Provisioning - Standard Image"),
        }
        for resource in native_creates:
            key = resource["address"].rsplit('["', 1)[-1].removesuffix('"]')
            collection, display_name = endpoints[key]
            url = f"https://graph.microsoft.com/beta/{collection}"
            while url:
                response = strict_json(graph([
                    "az", "rest", "--method", "GET", "--url", url,
                    "--only-show-errors", "--output", "json",
                ]).stdout)
                if any(item.get("displayName") == display_name for item in response.get("value", [])):
                    raise ValueError(
                        f"Endpoint policy {key} already exists in Graph; import the reviewed object before planning creation")
                url = response.get("@odata.nextLink")


def validate_claims(claims, fields, role, expected_subject):
    scope = fields["scope"]
    environment = workflow_environment(scope, role)
    owner, repository = fields["repository"].split("/", 1)
    immutable_subject = (f'repo:{owner}@{fields["repository_owner_id"]}/'
                         f'{repository}@{fields["repository_id"]}:environment:{environment}')
    expected = {
        "iss": "https://token.actions.githubusercontent.com",
        "aud": "api://AzureADTokenExchange",
        "sub": expected_subject, "repository": fields["repository"],
        "environment": environment, "sha": fields["commit_sha"],
        "workflow_ref": fields["workflow_ref"], "workflow_sha": fields["workflow_sha"],
        "job_workflow_ref": fields["job_workflow_ref"].replace("terraform-plan.yml", f"terraform-{role}.yml"),
        "job_workflow_sha": fields["job_workflow_sha"],
        **{key: str(fields[key]) for key in IDENTIFIERS},
    }
    if (role not in {"plan", "apply"} or (":job_workflow_ref:" not in expected_subject and expected_subject != immutable_subject)
            or any(claims.get(key) != value for key, value in expected.items())):
        raise ValueError("GitHub OIDC claims do not match the authorized workflow")


def check_job_claims(fields):
    env = os.environ
    selected = env["EXPECTED_ROLE_CLIENT_ID"].lower()
    other = env["EXPECTED_OTHER_ROLE_CLIENT_ID"].lower()
    uuid_pattern = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    if (not re.fullmatch(uuid_pattern, selected) or not re.fullmatch(uuid_pattern, other)
            or selected == other or env["SECURE_ROLE"] not in {"plan", "apply"}):
        raise ValueError("PLAN and APPLY must use distinct configured identities")
    location = urlsplit(env["ACTIONS_ID_TOKEN_REQUEST_URL"])
    if (location.scheme != "https" or not location.hostname
            or not location.hostname.endswith(".actions.githubusercontent.com")
            or location.username or location.password):
        raise ValueError("Unexpected GitHub OIDC endpoint")
    query = dict(parse_qsl(location.query))
    query["audience"] = "api://AzureADTokenExchange"
    request = Request(urlunsplit(location._replace(query=urlencode(query))), headers={
        "Authorization": f'Bearer {env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]}',
    })
    with urlopen(request, timeout=30) as response:
        token = strict_json(response.read())["value"]
    payload = token.split(".")[1]
    claims = strict_json(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    validate_claims(claims, fields, env["SECURE_ROLE"], env["EXPECTED_OIDC_SUBJECT"])


def context(scope, stack, region, component):
    storage_scope, key = binding(scope, stack)
    env = os.environ
    if (env["GITHUB_RUN_ATTEMPT"] != "1" or env["GITHUB_REF"] != "refs/heads/main"
            or (env["GITHUB_REF_PROTECTED"] != "true" and not (
                scope == "test" and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            ))):
        raise ValueError("Require a first-attempt run on main with protected execution")
    for claim in ("REPOSITORY_ID", "REPOSITORY_OWNER_ID"):
        if env[f"GITHUB_{claim}"] != env[f"EXPECTED_{claim}"]:
            raise ValueError("Unexpected repository identity")
    sha = env["GITHUB_SHA"]
    if command(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.decode().strip() != sha:
        raise ValueError("Checkout does not match the triggering commit")
    details = check_terraform("terraform")
    runner_kind = ("self-hosted" if stack in environment_registry().get("private_runner_domains", ["avd", "w365"])
                   else "github-hosted")
    if env["EXECUTION_RUNNER_ENVIRONMENT"] != runner_kind:
        raise ValueError("Unexpected runner class")
    runner_image = (env["PRIVATE_RUNNER_IMAGE"] if runner_kind == "self-hosted"
                    else f'{env["ImageOS"]}@{env["ImageVersion"]}')
    if not runner_image.strip():
        raise ValueError("Missing runner image identity")
    security_gate(ROOT)
    require_coordinated_writers(ROOT)
    scope_json = strict_json(env["TF_VAR_resolved_scope_json"])
    if scope_json != load_scope(ROOT, scope, require_values=True, domain=stack):
        raise ValueError("Resolved scope input changed")
    tenant_json = strict_json(env["TF_VAR_resolved_tenant_json"]) if scope != "tenant" else None
    if scope != "tenant":
        tenant = load_scope(ROOT, "tenant", require_values=True, domain="identity", test_preparation=True)
        expected_tenant = {"tenant": tenant["tenant"], "stacks": {"identity": {
            "identity": tenant["stacks"]["identity"]["identity"]}}}
        if tenant_json != expected_tenant:
            raise ValueError("Resolved tenant input changed")
    storage = scope_json if scope == storage_scope else load_scope(
        ROOT, storage_scope, require_values=True, domain="network")
    storage_global = storage["global"]
    backend = {field: storage_global["state_backend"][field] for field in
               ("resource_group_name", "storage_account_name", "container_name")}
    backend.update(subscription_id=storage_global["subscription_id"], key=key)
    check_backend(backend, key)
    lockfile = ROOT / "stacks" / stack / ".terraform.lock.hcl"
    tracked = command(["git", "-C", str(ROOT), "show", f"HEAD:stacks/{stack}/.terraform.lock.hcl"]).stdout
    if tracked != lockfile.read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError("Provider lockfile differs from the triggering commit")
    with lockfile.open(encoding="ascii") as stream:
        providers = {address: settings["version"] for block in hcl2.load(stream)["provider"]
                     for address, settings in block.items()}
    targets = resolve(ROOT, scope, stack, region, component)
    if scope_json != load_scope(ROOT, scope, require_values=True, domain=stack):
        raise ValueError("Scope values changed while resolving targets")
    config = json.dumps({"scope": scope_json, "tenant": tenant_json, "targets": targets},
                        sort_keys=True, separators=(",", ":")).encode("ascii")
    fields = {field: int(env[f"GITHUB_{field.upper()}"]) for field in IDENTIFIERS}
    fields.update(
        repository=env["GITHUB_REPOSITORY"], workflow_ref=env["GITHUB_WORKFLOW_REF"],
        workflow_sha=env["GITHUB_WORKFLOW_SHA"],
        job_workflow_ref=f'{env["GITHUB_REPOSITORY"]}/.github/workflows/terraform-plan.yml@{env["GITHUB_REF"]}',
        job_workflow_sha=sha, commit_sha=sha, scope=scope, stack=stack,
        environment=workflow_environment(scope, "plan"), backend=backend,
        terraform_version=TERRAFORM_VERSION, providers=providers, region=region, component=component,
        lockfile_sha256=digest(lockfile.read_bytes()), config_sha256=digest(config),
        runner_platform=details["platform"], runner_image=runner_image,
    )
    return fields, scope_json, targets


def terraform(fields, arguments, *, allowed=(0,)):
    env = dict(os.environ)
    forbidden = ("TF_CLI_ARGS", "TF_CLI_CONFIG_FILE", "TF_REATTACH_PROVIDERS", "TF_LOG", "TF_WORKSPACE",
                 "TF_DATA_DIR", "TF_PLUGIN_CACHE")
    fallback = {"AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_CLIENT_SECRET",
                "AZURE_FEDERATED_TOKEN_FILE", "AZURE_CLIENT_CERTIFICATE_PATH"}
    if fallback & env.keys() or any(name.startswith(("MSI_", "IDENTITY_", "AZURE_STORAGE_")) for name in env):
        raise ValueError("Unexpected Azure credential fallback")
    arm_inputs = {"ARM_USE_OIDC", "ARM_CLIENT_ID", "ARM_TENANT_ID", "ARM_SUBSCRIPTION_ID"}
    if env.get("ARM_USE_OIDC", "true") != "true":
        raise ValueError("Terraform runtime requires OIDC")
    if any(name.startswith(forbidden) or (name.startswith("ARM_") and name not in arm_inputs) for name in env):
        raise ValueError("Unexpected Terraform or Azure execution override")
    if any(name.startswith("TF_VAR_") and name not in {
        "TF_VAR_resolved_scope_json", "TF_VAR_resolved_tenant_json",
    } for name in env):
        raise ValueError("Unexpected Terraform variable override")
    if (not env.get("ARM_CLIENT_ID") or env["ARM_CLIENT_ID"].lower() != env.get("EXPECTED_ROLE_CLIENT_ID", "").lower()
            or not all(env.get(key) for key in
                       ("ARM_TENANT_ID", "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"))):
        raise ValueError("Missing or unexpected Terraform runtime credentials")
    operation = arguments[0]
    if env.get("SECURE_ROLE") == "plan" and not (
        operation in {"init", "version", "show"} or arguments == ["state", "pull"]
        or (operation == "plan" and arguments.count("-lock=false") == 1
            and not any(flag.startswith("-lock=") and flag != "-lock=false" for flag in arguments))
    ):
        raise ValueError("Unexpected Terraform operation for the PLAN identity")
    env.pop("GH_TOKEN", None)
    env.pop("STATE_INTEGRITY_APPROVALS", None)
    env.pop("ACCEPT_NONPRODUCTION_STATE_RISK", None)
    if "_data_dir" in fields:
        env["TF_DATA_DIR"] = str(fields["_data_dir"])
        env["TF_CLI_CONFIG_FILE"] = str(fields["_data_dir"].parent / "terraform.rc")
    env.update(ARM_USE_OIDC="true", ARM_USE_CLI="false", ARM_USE_AZUREAD="true", ARM_USE_MSI="false",
               ARM_RESOURCE_PROVIDER_REGISTRATIONS="none", TF_IN_AUTOMATION="true")
    check_terraform("terraform")
    return command(["terraform", f'-chdir={ROOT / "stacks" / fields["stack"]}', *arguments],
                   env=env, allowed=allowed)



def require_storage_baseline(manifest):
    """Verify observable Storage controls, not effective external writer exclusion."""
    accounts = [manifest["backend"], *(item["backend"] for item in manifest["dependencies"].values())]
    seen = set()
    for backend in accounts:
        identity = tuple(backend[name] for name in ("subscription_id", "resource_group_name", "storage_account_name"))
        if identity in seen:
            continue
        seen.add(identity)
        subscription, group, account = identity
        expected = f"/subscriptions/{subscription}/resourceGroups/{group}/providers/Microsoft.Storage/storageAccounts/{account}"
        metadata = strict_json(command([
            "az", "storage", "account", "show", "--subscription", subscription,
            "--resource-group", group, "--name", account,
            "--query", "{id:id,sharedKey:allowSharedKeyAccess,publicBlob:allowBlobPublicAccess}",
            "--output", "json", "--only-show-errors",
        ]).stdout)
        if (str(metadata.get("id", "")).lower() != expected.lower()
                or metadata.get("sharedKey") is not False or metadata.get("publicBlob") is not False):
            raise ValueError("Nonproduction State storage baseline is not satisfied")


def require_identity(scope_json):
    env = os.environ
    account = strict_json(command(["az", "account", "show", "--output", "json"]).stdout)
    settings = scope_json["global"]
    if (account["user"]["type"] != "servicePrincipal"
            or account["environmentName"] != "AzureCloud"
            or env["ARM_CLIENT_ID"].lower() != env["EXPECTED_ROLE_CLIENT_ID"].lower()
            or account["user"]["name"].lower() != env["ARM_CLIENT_ID"].lower()
            or account["tenantId"].lower() != settings["tenant_id"].lower()
            or env["ARM_TENANT_ID"].lower() != settings["tenant_id"].lower()
            or ("subscription_id" in settings and
                (account["id"].lower() != settings["subscription_id"].lower()
                 or env["ARM_SUBSCRIPTION_ID"].lower() != settings["subscription_id"].lower()))):
        raise ValueError("Unexpected Azure runtime identity or target")


def initialize(fields):
    data_dir = fields["_data_dir"]
    data_dir.mkdir(mode=0o700)
    (data_dir.parent / "terraform.rc").write_text("", encoding="ascii")
    flags = ["init", "-input=false", "-lockfile=readonly"]
    if fields.get("_apply"):
        metadata = (data_dir.parent / "backend.json").read_bytes()
        verify_backend_metadata(metadata, fields["backend"])
        # Terraform 1.9.5 can consult cached backend metadata even with
        # -backend=false. Install it only after init in an empty data dir.
        terraform(fields, [*flags, "-backend=false"])
        (data_dir / "terraform.tfstate").write_bytes(metadata)
    else:
        terraform(fields, [*flags, "-reconfigure",
                           *(f"-backend-config={key}={value}" for key, value in fields["backend"].items()),
                           "-backend-config=use_azuread_auth=true"])
    details = strict_json(terraform(fields, ["version", "-json"]).stdout)
    if details["provider_selections"] != fields["providers"]:
        raise ValueError("Provider selection differs from the lockfile")


def protect_plan(path, mode):
    key = os.environ.pop("PLAN_KEY", "")
    if len(key) < 32 or "\n" in key or "\r" in key:
        raise ValueError("Configure a protected, single-line plan encryption key with at least 32 characters")
    source = path if mode == "encrypt" else path.with_suffix(path.suffix + ".gpg")
    output = source.with_name(source.name + ".gpg") if mode == "encrypt" else path
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        operation = ["--symmetric", "--cipher-algo", "AES256"] if mode == "encrypt" else ["--decrypt"]
        command(["gpg", "--batch", "--yes", "--no-symkey-cache", "--pinentry-mode", "loopback",
                 "--passphrase-fd", "0", *operation, "--output", str(temporary_path), str(source)],
                data=(key + "\n").encode())
        os.replace(temporary_path, output)
    finally:
        temporary_path.unlink(missing_ok=True)


def bundle(plan, manifest, directory):
    encrypted = directory / "payload.zip"
    with ZipFile(encrypted, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        archive.write(plan, "tfplan")
        metadata = (directory / "terraform-data" / "terraform.tfstate").read_bytes()
        verify_backend_metadata(metadata, manifest["backend"])
        archive.writestr("backend.json", metadata)
    protect_plan(encrypted, "encrypt")
    encrypted.unlink()
    plan.unlink()


def download(fields, artifact_id, directory, *, fetch=None):
    fetch = fetch or (lambda *args: command(["gh", *args]).stdout)
    if not re.fullmatch(r"[1-9][0-9]*", artifact_id):
        raise ValueError("Invalid artifact ID")
    repository = fields["repository"]
    base = f"repos/{repository}/actions"
    endpoint = f"{base}/artifacts/{artifact_id}"
    artifact = strict_json(fetch("api", endpoint))
    run = strict_json(fetch("api", f'{base}/runs/{fields["run_id"]}'))
    if (artifact["id"] != int(artifact_id) or artifact["expired"] is not False
            or artifact["workflow_run"]["id"] != fields["run_id"]
            or artifact["workflow_run"]["repository_id"] != fields["repository_id"]
            or artifact["workflow_run"]["head_repository_id"] != fields["repository_id"]
            or artifact["workflow_run"]["head_sha"] != fields["commit_sha"]
            or run["id"] != fields["run_id"] or run["run_attempt"] != fields["run_attempt"]
            or run["head_sha"] != fields["commit_sha"]
            or run["repository"]["id"] != fields["repository_id"]
            or run["repository"]["owner"]["id"] != fields["repository_owner_id"]):
        raise ValueError("Artifact is not from the authorized workflow run")
    if not 0 < artifact["size_in_bytes"] <= 128 * 1024 * 1024:
        raise ValueError("Unsupported artifact size")
    data = fetch("api", f"{endpoint}/zip")
    if artifact["digest"] != f"sha256:{digest(data)}":
        raise ValueError("Artifact archive digest mismatch")
    with ZipFile(BytesIO(data)) as archive:
        if archive.namelist() != ["payload.zip.gpg"] or archive.infolist()[0].file_size > 128 * 1024 * 1024:
            raise ValueError("Unexpected artifact archive contents")
        encrypted = directory / "payload.zip.gpg"
        encrypted.write_bytes(archive.read("payload.zip.gpg"))
    attestations = strict_json(fetch(
        "attestation", "verify", str(encrypted), "--repo", repository,
        "--signer-workflow", f"{repository}/.github/workflows/terraform-plan.yml",
        "--signer-digest", fields["job_workflow_sha"], "--source-digest", fields["commit_sha"],
        "--source-ref", "refs/heads/main", "--cert-oidc-issuer", "https://token.actions.githubusercontent.com",
        "--predicate-type", "https://slsa.dev/provenance/v1", "--format", "json",
    ))
    invocation = f'https://github.com/{repository}/actions/runs/{fields["run_id"]}/attempts/{fields["run_attempt"]}'
    expected_certificate = {
        "sourceRepositoryIdentifier": str(fields["repository_id"]),
        "sourceRepositoryOwnerIdentifier": str(fields["repository_owner_id"]),
        "runInvocationURI": invocation,
        "buildConfigURI": f'https://github.com/{fields["workflow_ref"]}',
        "buildConfigDigest": fields["workflow_sha"],
        "buildSignerURI": f'https://github.com/{fields["job_workflow_ref"]}',
    }
    encrypted_digest = digest(encrypted.read_bytes())

    def verified(item):
        result = item["verificationResult"]
        statement = result["statement"]
        return (
            statement.get("predicateType") == "https://slsa.dev/provenance/v1"
            and any(subject["digest"].get("sha256") == encrypted_digest for subject in statement["subject"])
            and all(result["signature"]["certificate"].get(key) == value
                    for key, value in expected_certificate.items())
        )

    if not isinstance(attestations, list) or not any(verified(item) for item in attestations):
        raise ValueError("Plan attestation does not bind the expected run attempt and workflow")
    print(json.dumps({"event": "verified_artifact", "artifact_id": int(artifact_id),
                      "run_id": fields["run_id"], "archive_digest": artifact["digest"]}))


def verify_execution_context(manifest, fields, dispatch=None):
    """Match the signed producer context; never bypass strict production or private runner checks."""
    differences = sorted(key for key, value in fields.items() if manifest[key] != value)
    if not differences:
        return
    env = os.environ if dispatch is None else dispatch
    if differences == ["runner_image"] and fields.get("scope") == "test":
        pattern = r"(ubuntu-?[0-9]+(?:[.-][0-9]+)*)@([0-9]+(?:\.[0-9]+){1,3})"
        producer = re.fullmatch(pattern, manifest["runner_image"])
        consumer = re.fullmatch(pattern, fields["runner_image"])
        entry = environment_registry()["scopes"]["test"]
        if (producer and consumer and producer[1] == consumer[1]
                and tuple(map(int, consumer[2].split("."))) > tuple(map(int, producer[2].split(".")))
                and fields.get("runner_platform") == "linux_amd64"
                and fields.get("stack") not in environment_registry().get("private_runner_domains", ["avd", "w365"])
                and entry["enabled"] and entry["security_profile"] == "nonproduction"
                and entry["allow_self_review"]
                and env.get("ACCEPT_TEST_RUNNER_IMAGE_UPDATE") == "true"
                and env.get("EXECUTION_RUNNER_ENVIRONMENT") == "github-hosted"
                and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
                and env.get("GITHUB_RUN_ATTEMPT") == "1"
                and env.get("GITHUB_REF") == "refs/heads/main"
                and env.get("GITHUB_REF_PROTECTED") == "true"
                and env.get("REQUESTED_SCOPE") == "test"
                and env.get("REQUESTED_STACK") == fields.get("stack")
                and env.get("REQUESTED_ACTION") == "apply"
                and env.get("TARGET_ENVIRONMENT") == workflow_environment("test", "apply")
                and env.get("SECURE_ROLE") == "apply"):
            print(f"::warning::Explicit TEST runner image update accepted: {producer[0]} -> {consumer[0]}")
            return
    # Field names are fixed contract identifiers; do not expose configuration values.
    raise ValueError("Manifest differs from the authorized execution context: " + ", ".join(differences))


def verify_payload(fields, directory):
    with ZipFile(directory / "payload.zip") as archive:
        if (archive.namelist() != ["manifest.json", "tfplan", "backend.json"]
                or archive.getinfo("manifest.json").file_size > 64 * 1024
                or archive.getinfo("backend.json").file_size > 64 * 1024
                or archive.getinfo("tfplan").file_size > 128 * 1024 * 1024):
            raise ValueError("Unexpected plan bundle contents")
        manifest_bytes = archive.read("manifest.json")
        manifest = validate_manifest(strict_json(manifest_bytes))
        verify_execution_context(manifest, fields)
        plan = archive.read("tfplan")
        if digest(plan) != manifest["plan_sha256"]:
            raise ValueError("Saved plan digest mismatch")
        verify_saved_backend(BytesIO(plan), manifest["backend"])
        metadata = archive.read("backend.json")
        verify_backend_metadata(metadata, manifest["backend"])
        (directory / "backend.json").write_bytes(metadata)
        (directory / "tfplan").write_bytes(plan)
    print(json.dumps({"event": "verified_plan", "manifest_sha256": digest(manifest_bytes),
                      "plan_sha256": manifest["plan_sha256"]}))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("claims", "plan", "drift", "verify", "apply"))
    parser.add_argument("scope")
    parser.add_argument("stack", choices=STACKS)
    parser.add_argument("region")
    parser.add_argument("component")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--artifact-id", default="")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        fields, config, targets = context(args.scope, args.stack, args.region, args.component)
        directory = args.directory.resolve()
        plan = directory / "tfplan"
        if args.mode == "claims":
            check_job_claims(fields)
            return 0
        if os.environ["SECURE_ROLE"] != ("plan" if args.mode in {"plan", "drift"} else "apply"):
            raise ValueError("Unexpected workflow role for this operation")
        if args.mode in {"verify", "apply"}:
            download(fields, args.artifact_id, directory)
            protect_plan(directory / "payload.zip", "decrypt")
            manifest = verify_payload(fields, directory)
            approval_mode = require_apply_controls(manifest, os.environ.get("STATE_INTEGRITY_APPROVALS", ""),
                                                   os.environ.get("EXPECTED_ROLE_CLIENT_ID", ""), dispatch=os.environ)
            if approval_mode == "nonproduction-risk-accepted":
                print("::warning::Nonproduction State risk accepted for this dispatch; external writer exclusion is NOT verified.")
            if args.mode == "verify":
                return 0
        else:
            manifest = None
        require_identity(config)
        before = snapshot(args.scope, args.stack, fields["backend"], config)
        if manifest:
            require_same_snapshot(manifest, before, generation=True)
        execution = dict(fields, _data_dir=directory / "terraform-data", _apply=bool(manifest))
        initialize(execution)
        require_same_snapshot(before, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
        script = ROOT / "scripts"
        validation_env = dict(os.environ, ENVIRONMENT=args.scope)
        if args.stack == "services" and any(runner.get("enabled") for runner in (config["platform_ops"].get("github_vmss_runners") or {}).values()):
            command(["bash", str(script / "verify-live-readiness.sh"), args.scope], env=validation_env)
        if not manifest and args.stack in {"network", "avd", "w365"}:
            raw = terraform(execution, ["state", "pull"]).stdout
            command([sys.executable, str(script / "domain-state-moves.py"), args.stack],
                    data=raw, cwd=ROOT / "stacks" / args.stack)
        if manifest:
            if args.stack == "w365":
                command([sys.executable, str(script / "validate-cloud-pc-steering.py"), "--live-scope", args.scope],
                        env=validation_env)
            if args.stack == "services":
                model = terraform(execution, ["show", "-json", str(plan)]).stdout
                command([sys.executable, str(script / "guard-runner-plan.py")], data=model)
                if args.component == "aib-identities":
                    require_aib_identity_plan(strict_json(model), targets)
            if args.stack == "endpoint":
                require_endpoint_migration_guard(strict_json(
                    terraform(execution, ["show", "-json", str(plan)]).stdout), config)
            require_same_snapshot(before, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
            if require_apply_controls(manifest, os.environ.get("STATE_INTEGRITY_APPROVALS", ""),
                                      os.environ.get("EXPECTED_ROLE_CLIENT_ID", ""), dispatch=os.environ) != approval_mode:
                raise ValueError("State approval mode changed before APPLY")
            terraform(execution, ["apply", "-input=false", "-lock=true", "-lock-timeout=0s", str(plan)])
            after = snapshot(args.scope, args.stack, fields["backend"], config)
            if (after["state"]["lineage"] != before["state"]["lineage"]
                    or after["state"]["serial"] < before["state"]["serial"]
                    or (after["state"]["serial"] == before["state"]["serial"]
                        and after["state"]["content_sha256"] != before["state"]["content_sha256"])):
                raise ValueError("Unexpected post-apply state generation")
            require_same_snapshot(dict(before, state=after["state"]), after, generation=True)
            print(json.dumps({"event": "post_apply", **after}))
            if args.stack == "endpoint":
                validator = config["stacks"]["endpoint"].get("validation_script")
                if validator:
                    if validator != "scripts/validate-intune-policy-conflicts.sh":
                        raise ValueError("Unsupported Intune validator")
                    command(["bash", str(ROOT / validator)], env=validation_env)
            # A second native lock changes Azure Blob metadata and can invalidate
            # our own post-APPLY fingerprint. Only the explicitly accepted
            # nonproduction path may omit that lock for convergence (never APPLY).
            lock = "-lock=true"
            if approval_mode == "nonproduction-risk-accepted":
                require_same_snapshot(after, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
                lock = "-lock=false"
            check = terraform(execution, ["plan", "-input=false", "-detailed-exitcode", lock,
                                       f"-var=environment={args.scope}", *targets], allowed=(0, 2))
            require_same_snapshot(after, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
            if check.returncode:
                raise ValueError("Apply ran but the post-apply check reports changes")
            return 0
        flags = ["plan", "-input=false", "-lock=false", f"-var=environment={args.scope}", *targets]
        if args.mode == "drift":
            result = terraform(execution, [*flags, "-detailed-exitcode"], allowed=(0, 2))
            require_same_snapshot(before, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
            return result.returncode
        terraform(execution, [*flags, f"-out={plan}"])
        verify_saved_backend(plan, fields["backend"])
        require_same_snapshot(before, snapshot(args.scope, args.stack, fields["backend"], config), generation=True)
        plan_model = strict_json(terraform(execution, ["show", "-json", str(plan)]).stdout)
        if args.stack == "endpoint":
            require_endpoint_migration_guard(plan_model, config)
        if args.stack == "services" and args.component == "aib-identities":
            require_aib_identity_plan(plan_model, targets)
        actions = [item["change"]["actions"] for item in plan_model.get("resource_changes", [])
                   if item["change"]["actions"] != ["no-op"]]
        counts = {
            "create": sum("create" in value for value in actions),
            "update": sum("update" in value for value in actions),
            "delete": sum("delete" in value for value in actions),
            "replace": sum("create" in value and "delete" in value for value in actions),
        }
        summary = json.dumps({"scope": args.scope, "stack": args.stack, "resource_counts": counts}, separators=(",", ":"))
        print(summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
                output.write(
                    f"### Terraform / {args.stack}\n\n"
                    f"| Create | Update | Delete | Replace |\n"
                    f"|---:|---:|---:|---:|\n"
                    f"| {counts['create']} | {counts['update']} | {counts['delete']} | {counts['replace']} |\n"
                )
        # The PLAN principal already has account metadata read access. Require
        # this check before the same-run attested bundle can be published; do
        # not expand APPLY's container-scoped permissions.
        if os.environ.get("ACCEPT_NONPRODUCTION_STATE_RISK") == "true":
            require_storage_baseline(dict(fields, **before))
            print(json.dumps({"event": "nonproduction_storage_baseline_verified",
                              "external_writer_exclusion_verified": False}))
        now = datetime.now(timezone.utc)
        manifest = dict(
            fields, **before, schema_version=1, plan_sha256=digest(plan.read_bytes()),
            created_at=now.isoformat().replace("+00:00", "Z"),
            expires_at=(now + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
        )
        validate_manifest(manifest)
        bundle(plan, manifest, directory)
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, BadZipFile, subprocess.SubprocessError) as exc:
        # Terraform, API and state payloads are excluded from failure logs.
        reason = str(exc) if type(exc) is ValueError else "Invalid execution context or external response"
        print(f"Secure rollout blocked: {reason}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
