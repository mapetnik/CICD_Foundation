"""Validate local inputs for the approved Phase 2B collector without cloud access."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from deployment_contract import binding
from plan_manifest import check_backend, strict_json
from scope_values import load_scope
from state_security_evidence import ROOT, UUID, inventory

EVIDENCE = Path("docs/evidence/security")
ORIGINAL_MANIFEST_DIGEST = "89151375a26c93736b014a2fdce2b669ecc797e70a8348f326f84c1f745eb3f4"
MANIFEST_34_DIGEST = "1672beb1cfd35d0c79233b98561deddd7cc914aea9e3d65cb0353bba70f121ca"
MANIFEST_35_DIGEST = "95d9664b9884c07a01904c5cb48a00ab9576488fef963009028642b41709b5e7"
MANIFEST_DIGEST = "182d67ef6a4ed0172d5f43d3974c8418d0294665ff67904df5023ca379443012"
CANDIDATE_MANIFEST_DIGEST = "c68227ecf9a102de2ee6d5065cf723adc58099893478f8d592fa67e26522ff78"
CANDIDATE_INVENTORY_DIGEST = "e1972926709b96489305bdd037c5236525fc25811d955bd43fabaadc96619edb"
HISTORICAL_OPERATIONS_DIGEST = "7cc83135037a901f76309d97bd5f0524aaf5c929218d8dc07441dcb6ffc554dc"
SCOPES = ("tenant", "test", "prod")
SUBSCRIPTION_SCOPES = {"test", "prod"}
ROUTINE_ROLES = {"PLAN", "APPLY"}
PRIVILEGED_ROLES = {"RUNNER_INITIALIZE", "RUNNER_DESTROY", "RECOVERY", "UNLOCK"}
CLIENT_ROLES = ROUTINE_ROLES | {"RUNNER_INITIALIZE", "RUNNER_DESTROY"}
EXAMPLE_UUIDS = {"00000000-0000-0000-0000-000000000000", "12345678-1234-1234-1234-123456789abc"}


class MissingInput(ValueError):
    pass


class SubscriptionConflict(ValueError):
    """Safe diagnostics for an inconsistent independent subscription assignment."""


def json_file(path):
    return strict_json(path.read_bytes())


def catalog_digest(document):
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def inspect_candidate(root=ROOT):
    """Validate the repository candidate without authorizing live collection."""
    manifest = json_file(root / EVIDENCE / "azure-collection-manifest.json")
    baseline = json_file(root / EVIDENCE / "state-target-inventory.json")
    operations = manifest.get("operations")
    if (catalog_digest(manifest) != CANDIDATE_MANIFEST_DIGEST
            or catalog_digest(baseline) != CANDIDATE_INVENTORY_DIGEST
            or not isinstance(operations, list) or len(operations) != 36
            or catalog_digest(operations) != HISTORICAL_OPERATIONS_DIGEST
            or any(not isinstance(op, dict) or op.get("method") != "GET" for op in operations)
            or manifest.get("execution_authorized") is not False
            or manifest.get("live_collection_status") != "NOT_EXECUTED"):
        raise ValueError("Invalid or modified local candidate evidence")
    targets = baseline.get("targets")
    if (not isinstance(targets, list) or len(targets) != 13
            or len({target["id"] for target in targets}) != 13
            or baseline != inventory(root) or manifest.get("targets") != targets):
        raise ValueError("Candidate inventory differs from repository bindings")
    return targets


def approved_manifest(root=ROOT):
    manifest = json_file(root / EVIDENCE / "azure-collection-manifest.json")
    digest = catalog_digest(manifest)
    operations = manifest.get("operations", [])
    if (digest != MANIFEST_DIGEST or len(operations) != 36
            or any(op["method"] != "GET" for op in operations)):
        raise ValueError("Approved 36-operation manifest differs from its pinned content")
    previous35 = dict(manifest, operations=operations[:35], operation_inventory={"added": ["subscription_storage_accounts", "storage_account_blob_containers"], "original_count": 33})
    if catalog_digest(previous35) != MANIFEST_35_DIGEST:
        raise ValueError("Original 35-operation manifest differs from its pinned content")
    previous = dict(manifest, operations=operations[:34], operation_inventory={"added": ["subscription_storage_accounts"], "original_count": 33})
    if catalog_digest(previous) != MANIFEST_34_DIGEST:
        raise ValueError("Original 34-operation manifest differs from its pinned content")
    original = {key: value for key, value in manifest.items() if key != "operation_inventory"}
    original["operations"] = operations[:33]
    if catalog_digest(original) != ORIGINAL_MANIFEST_DIGEST:
        raise ValueError("Original 33-operation manifest differs from its pinned content")
    return manifest


def inspect_contract(root=ROOT):
    manifest = approved_manifest(root)
    baseline = json_file(root / EVIDENCE / "state-target-inventory.json")
    if baseline != inventory(root) or manifest["targets"] != baseline["targets"]:
        raise ValueError("The repository inventory and approved target mappings differ")
    if len(baseline["targets"]) != 10 or len({row["id"] for row in baseline["targets"]}) != 10:
        raise ValueError("Expected ten distinct State bindings")
    return baseline["targets"]


def require_fields(document, expected, label):
    if not isinstance(document, dict) or document.keys() - expected:
        raise ValueError(f"{label}: malformed or unexpected fields")
    if expected - document.keys() or any(value is None or value == "" for value in document.values()):
        raise MissingInput(f"{label}: required input missing")


def approved_path(raw, label):
    if not isinstance(raw, str) or not raw or not Path(raw).is_absolute():
        raise ValueError(f"{label}: an explicit absolute directory path is required")
    try:
        path = Path(raw).resolve(strict=True)
    except FileNotFoundError:
        raise MissingInput(f"{label}: configured directory does not exist") from None
    if not path.is_dir():
        raise ValueError(f"{label}: expected a directory")
    return path


def export_directory(raw, root):
    path = approved_path(raw, "export_directory")
    if path.is_relative_to(root.resolve()) or any((parent / ".git").exists()
                                                  for parent in (path, *path.parents)):
        raise ValueError("export_directory must be outside the repository and other Git worktrees")
    return path


def uuid(value, label, examples):
    if (not isinstance(value, str) or not re.fullmatch(UUID, value) or value.lower() in examples
            or len(set(value.lower().replace("-", ""))) == 1):
        raise ValueError(f"{label}: malformed or example UUID")
    return value.lower()


def prepare(config, root=ROOT):
    test_only = config.get("phase") == "test"
    approved = inspect_candidate(root) if test_only else inspect_contract(root)
    if config.get("phase") == "subscription_storage_discovery":
        from azure_storage_discovery import discovery_configuration
        require_fields(config, {"phase", "collection_id", "collector", "subscriptions", "export_directory"}, "discovery configuration")
        require_fields(config["collector"], {"tenant_id", "object_id"}, "collector")
        validated = discovery_configuration(config["collector"]["tenant_id"], config["collector"]["object_id"],
                                            config["subscriptions"], config["collection_id"])
        validated.update(phase=config["phase"], export_directory=str(export_directory(config["export_directory"], root)))
        return validated
    if "phase" in config and not test_only:
        raise ValueError("Unknown collection phase")
    scopes = ("test",) if test_only else SCOPES
    subscription_scopes = {"test"} if test_only else SUBSCRIPTION_SCOPES
    if test_only:
        approved = [target for target in approved if target["scope"] == "test"]
    location = "values_files" if "values_files" in config else "values_directory"
    fields = {"collection_id", location, "export_directory", "collector",
              "management_root_group_id", "identities", "subscriptions"}
    require_fields(config, fields | ({"phase"} if test_only else set()), "collector configuration")
    if not isinstance(config["collection_id"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", config["collection_id"]):
        raise ValueError("collection_id: invalid approval reference")
    require_fields(config["collector"], {"tenant_id", "object_id"}, "collector")
    examples = EXAMPLE_UUIDS | {
        match.lower() for scope in SCOPES
        for match in re.findall(UUID, (root / "values" / f"{scope}.example.yaml").read_text(encoding="ascii"))
    }
    tenant = uuid(config["collector"]["tenant_id"], "collector.tenant_id", examples)
    group = uuid(config["management_root_group_id"], "management_root_group_id", examples)
    if group != tenant:
        raise ValueError("management_root_group_id must match the approved tenant ID")
    collector = uuid(config["collector"]["object_id"], "collector.object_id", examples)
    require_fields(config["subscriptions"], subscription_scopes, "subscriptions")
    subscriptions = {
        scope: uuid(value, f"subscriptions.{scope}", examples)
        for scope, value in config["subscriptions"].items()
    }
    if not test_only and subscriptions["test"] == subscriptions["prod"]:
        raise SubscriptionConflict("test and prod must have distinct approved subscriptions")
    if location == "values_files":
        paths = config[location]
        require_fields(paths, set(scopes), location)
    else:
        values = approved_path(config[location], location)
        paths = {scope: str(values / f"{scope}.yaml") for scope in scopes}
    output = export_directory(config["export_directory"], root)
    documents = {}
    for scope in scopes:
        raw_path = paths[scope]
        if not isinstance(raw_path, str) or not Path(raw_path).is_absolute():
            raise ValueError(f"{scope}: an absolute scope values file path is required")
        path = Path(raw_path)
        if not path.is_file():
            raise MissingInput(f"values_directory: {scope}.yaml is missing")
        if path.resolve().name != f"{scope}.yaml":
            raise ValueError(f"{scope}: values must resolve to the canonical non-example filename")
        documents[scope] = load_scope(root, scope, values_file=path, require_values=True,
                                      domain="identity" if scope == "tenant" else "network")
        if uuid(documents[scope]["global"]["tenant_id"], f"{scope}.global.tenant_id", examples) != tenant:
            raise ValueError(f"{scope}: tenant differs from the approved collector tenant")
    configured_subscriptions = {}
    for scope in subscription_scopes:
        value = documents[scope]["global"].get("subscription_id")
        if value is None or value == "":
            raise MissingInput(f"{scope}.global.subscription_id: required input missing")
        configured_subscriptions[scope] = uuid(value, f"{scope}.global.subscription_id", examples)
    if len(set(configured_subscriptions.values())) != len(subscription_scopes):
        raise SubscriptionConflict("scope values assign the same subscription to test and prod")
    if not test_only and configured_subscriptions == {"test": subscriptions["prod"], "prod": subscriptions["test"]}:
        raise SubscriptionConflict("scope values reverse the independently approved test/prod assignment")
    for scope in subscription_scopes:
        if configured_subscriptions[scope] != subscriptions[scope]:
            raise SubscriptionConflict(f"{scope}.global.subscription_id differs from the approved subscription")
    accounts = {documents[scope]["global"]["state_backend"]["storage_account_name"] for scope in subscription_scopes}
    if len(accounts) != len(subscription_scopes):
        raise SubscriptionConflict("test and prod must resolve to distinct Storage Accounts")
    resolved = inventory(root, documents=documents, scopes=scopes)["targets"]
    by_id = {target["id"]: target for target in resolved}
    expected_ids = {target["id"] for target in approved}
    if len(resolved) != len(expected_ids) or by_id.keys() != expected_ids:
        raise ValueError("Resolved inventory differs from the approved bindings")
    require_fields(config["identities"], expected_ids, "identities")
    role_by_object, client_by_object, object_by_client, reference = {}, {}, {}, {}
    for expected in approved:
        name = expected["id"]
        target = by_id[name]
        storage_scope, key = binding(target["scope"], target["stack"])
        if key != expected["backend"]["key"]:
            raise ValueError(f"{name}: backend key differs from approved inventory")
        check_backend(target["backend"], key)
        if target["backend"]["storage_account_name"] == "sttesttfstate01":
            raise ValueError(f"{name}: documented example Storage Account is not accepted")
        backend_subscription = uuid(target["backend"]["subscription_id"], f"{name}.subscription_id", examples)
        if target["storage_scope"] != storage_scope or backend_subscription != subscriptions[storage_scope]:
            raise SubscriptionConflict(f"{name}: resolved backend uses a different subscription")
        for dependency in target["dependencies"]:
            required = by_id.get(dependency["id"])
            if (not required or dependency["id"] not in expected["potential_dependencies"]
                    or required["backend"] != dict(target["backend"], key=dependency["key"])):
                raise ValueError(f"{name}: conflicting Network dependency target")
        permitted = ROUTINE_ROLES | {"RECOVERY", "UNLOCK"}
        permitted |= {role for role in CLIENT_ROLES & PRIVILEGED_ROLES if expected["identity_references"].get(role)}
        mapping = config["identities"][name]
        if not isinstance(mapping, dict) or mapping.keys() - permitted:
            raise ValueError(f"{name}.identities: malformed or unexpected roles")
        require_fields({role: value for role, value in mapping.items() if role in ROUTINE_ROLES},
                       ROUTINE_ROLES, f"{name}.identities")
        for role, identity in mapping.items():
            label = f"{name}.{role}"
            require_fields(identity, {"object_id", "client_id"} if role in CLIENT_ROLES else {"object_id"}, label)
            object_id = uuid(identity["object_id"], f"{label}.object_id", examples)
            if object_id == collector or role_by_object.setdefault(object_id, role) != role:
                raise ValueError(f"{label}: collector, routine and privileged identity mappings must be distinct")
            if role in CLIENT_ROLES:
                client = uuid(identity["client_id"], f"{label}.client_id", examples)
                ref = expected["identity_references"][role]
                if (reference.setdefault(ref, (client, object_id)) != (client, object_id)
                        or object_by_client.setdefault(client, object_id) != object_id
                        or client_by_object.setdefault(object_id, client) != client):
                    raise ValueError(f"{label}: conflicting client, object or workflow reference")
        target["approved_identities"] = mapping
    return {"collection_id": config["collection_id"], "collector": config["collector"], "subscriptions": subscriptions,
            "management_root_group_id": group, "export_directory": str(output), "targets": resolved}


def resolve_local(approved, root=ROOT, env=None):
    """Use exact local paths and explicitly scoped inputs; never use CLI caches for approval."""
    env = os.environ if env is None else env
    configured = env.get("APPROVED_VALUES_DIRECTORY")
    default = Path(configured) if configured else root / "values"
    paths = {scope: env.get(f"CONFIG_VALUES_{scope.upper()}_FILE") or str(default / f"{scope}.yaml")
             for scope in SCOPES}
    missing = [f"approved {scope}.yaml" for scope, path in paths.items() if not Path(path).is_file()]
    fields = {
        "collection_id": "APPROVED_COLLECTION_ID",
        "management_root_group_id": "APPROVED_MANAGEMENT_ROOT_GROUP_ID",
        "export_directory": "PROTECTED_EVIDENCE_DIRECTORY",
    }
    config = {"values_files": paths, "collector": {}, "identities": {}, "subscriptions": {}}
    for scope in ("test", "prod"):
        variable = f"APPROVED_{scope.upper()}_SUBSCRIPTION_ID"
        config["subscriptions"][scope] = env.get(variable)
        if not config["subscriptions"][scope]:
            missing.append(variable)
    for name, variable in fields.items():
        config[name] = env.get(variable)
        if not config[name]:
            missing.append(variable)
    for name, variable in (("tenant_id", "APPROVED_COLLECTOR_TENANT_ID"),
                           ("object_id", "APPROVED_COLLECTOR_OBJECT_ID")):
        config["collector"][name] = env.get(variable)
        if not config["collector"][name]:
            missing.append(variable)
    for target in approved:
        identities = {}
        for role in sorted(CLIENT_ROLES):
            ref = target["identity_references"].get(role)
            if not ref:
                continue
            environment, field = ref.split("/")
            variable = f"APPROVED_{environment.upper().replace('-', '_')}_{field}"
            object_variable = variable + "_OBJECT_ID"
            if env.get(variable) and env.get(object_variable):
                identities[role] = {"client_id": env[variable], "object_id": env[object_variable]}
            elif role in ROUTINE_ROLES:
                missing.extend(key for key in (variable, object_variable) if not env.get(key))
        prefix = "APPROVED_" + target["id"].upper().replace("/", "_").replace("-", "_")
        for role in ("RECOVERY", "UNLOCK"):
            identifier = env.get(f"{prefix}_{role}_OBJECT_ID")
            if identifier:
                identities[role] = {"object_id": identifier}
        config["identities"][target["id"]] = identities
    if missing:
        raise MissingInput(", ".join(dict.fromkeys(missing)))
    return config

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, help="Operator-supplied JSON mapping outside source control")
    options = cli.parse_args()
    try:
        if options.config is None:
            config = resolve_local(inspect_contract())
        else:
            if not options.config.is_file():
                raise MissingInput("operator collector configuration file is missing")
            config = json_file(options.config)
        result = prepare(config)
    except MissingInput as exc:
        print(f"BLOCKED - OPERATOR INPUT REQUIRED: {exc}")
        return 2
    except SubscriptionConflict as exc:
        print(f"BLOCKED - CONFIGURATION CONFLICT OR VALIDATION FAILURE: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Parser errors can include input fragments. Never echo supplied values.
        print("BLOCKED - CONFIGURATION CONFLICT OR VALIDATION FAILURE", file=sys.stderr)
        return 1
    if result.get("phase") == "subscription_storage_discovery":
        print("Offline preflight verified the approved discovery configuration; backend bindings remain unresolved.")
    elif options.config and json_file(options.config).get("phase") == "test":
        print(f"Offline preflight verified the current TEST candidate catalog and {len(result['targets'])} bindings; live collection remains unapproved.")
    else:
        print(f"Offline preflight verified the approved catalog and {len(result['targets'])} bindings.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
