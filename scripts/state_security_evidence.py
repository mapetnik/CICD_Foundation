"""Inventory canonical Terraform State targets and assess sanitized Azure exports offline."""

import argparse
import copy
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import sys

from deployment_contract import STACKS, binding, environment_registry, workflow_environment
from environment_config import load_config
from plan_manifest import strict_json, timestamp
from scope_values import load_scope_domains
from state_fingerprint import dependency_keys

ROOT = Path(__file__).resolve().parents[1]
UNKNOWN = "UNKNOWN"
STORAGE = "Microsoft.Storage/storageAccounts"
CONTAINER = f"{STORAGE}/blobServices/containers"
BLOB = f"{CONTAINER}/blobs"
UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
CAMEL_ACTION = r"[A-Za-z0-9_./*-]{1,200}"
ARM_SCOPE = r"/(?:[A-Za-z0-9_.()-]+/)*[A-Za-z0-9_.()-]+"
OWNERS = ("PLAN", "APPLY", "RUNNER_INITIALIZE", "RUNNER_DESTROY", "RECOVERY", "UNLOCK",
          "STORAGE_ADMIN", "SUBSCRIPTION_ADMIN", "RESOURCE_GROUP_ADMIN", "EXTERNAL_UNRESOLVED")
INDIRECT_PATHS = {"APP_CREDENTIALS", "FEDERATION_MANAGEMENT", "DIRECTORY_ELEVATION", "PIM_ELIGIBLE",
                  "SYSTEM_AUTOMATION", "SAS_DELEGATION", "KEY_CUSTODY"}
EXTERNAL_FIELDS = (
    "shared_key", "account_sas", "service_sas", "user_delegation_sas", "stored_access_policy",
    "public_container", "public_network_access", "default_allow", "trusted_service_exception",
    "private_endpoint", "private_dns", "lifecycle_can_mutate_state", "soft_delete", "versioning",
    "hierarchical_namespace", "local_users_sftp", "nfs", "object_replication_state_writes",
)
PERMISSIONS = {
    "read_blob": ("data", "container", (f"{BLOB}/read",)),
    "read_properties_metadata": ("data", "container", (f"{BLOB}/read",)),
    "read_versions": ("data", "container", (f"{BLOB}/read",)),
    "create_blob": ("data", "container", (f"{BLOB}/write", f"{BLOB}/add/action")),
    "overwrite_blob": ("data", "container", (f"{BLOB}/write",)),
    "delete_blob": ("data", "container", (f"{BLOB}/delete",)),
    "delete_version": ("data", "container", (f"{BLOB}/delete", f"{BLOB}/deleteBlobVersion/action")),
    "permanent_delete": ("data", "container", (f"{BLOB}/permanentDelete/action",)),
    "move_blob": ("data", "container", (f"{BLOB}/move/action",)),
    "change_blob_acl": ("data", "container", (f"{BLOB}/manageOwnership/action", f"{BLOB}/modifyPermissions/action")),
    "hns_superuser": ("data", "container", (f"{BLOB}/runAsSuperUser/action",)),
    "change_blob_tags": ("data", "container", (f"{BLOB}/tags/write",)),
    "change_immutability": ("data", "container", (f"{BLOB}/immutableStorage/runAsSuperUser/action",)),
    "restore_copy_destination": ("data", "container", (f"{BLOB}/write",)),
    "undelete_blob": ("management", "container", (f"{CONTAINER}/write",)),
    "change_account_settings": ("management", "account", (f"{STORAGE}/write",)),
    "change_shared_key": ("management", "account", (f"{STORAGE}/write",)),
    "change_network": ("management", "account", (f"{STORAGE}/write",)),
    "change_soft_delete_versioning": ("management", "account", (f"{STORAGE}/blobServices/write",)),
    "change_lifecycle": ("management", "account", (f"{STORAGE}/managementPolicies/write",)),
    "change_container_policy": ("management", "container", (f"{CONTAINER}/write", f"{CONTAINER}/setAcl/action")),
    "change_storage_local_users": ("management", "account", (f"{STORAGE}/localUsers/write",)),
    "change_replication": ("management", "account", (f"{STORAGE}/objectReplicationPolicies/write",)),
    "delete_container": ("management", "container", (f"{CONTAINER}/delete",)),
    "delete_storage_account": ("management", "account", (f"{STORAGE}/delete",)),
    "list_keys": ("management", "account", (f"{STORAGE}/listKeys/action",)),
    "regenerate_key": ("management", "account", (f"{STORAGE}/regenerateKey/action",)),
    "account_sas_action": ("management", "account", (f"{STORAGE}/listAccountSas/action",)),
    "service_sas_action": ("management", "account", (f"{STORAGE}/listServiceSas/action",)),
    "delegation_key": ("management", "account", (f"{STORAGE}/blobServices/generateUserDelegationKey/action",)),
    "change_rbac": ("management", "container", ("Microsoft.Authorization/roleAssignments/write",
                                                  "Microsoft.Authorization/roleAssignments/delete")),
    "change_role_definition": ("management", "account", ("Microsoft.Authorization/roleDefinitions/write",)),
    **{f"lease_{verb}": ("data", "container", (f"{BLOB}/write",))
       for verb in ("acquire", "renew", "change", "release", "break")},
}
READ = {"read_blob", "read_properties_metadata", "read_versions"}
LEASE = {name for name in PERMISSIONS if name.startswith("lease_")}
ADMIN = {name for name, value in PERMISSIONS.items() if value[0] == "management"}
BYPASS = set(EXTERNAL_FIELDS) - {"private_endpoint", "private_dns", "soft_delete", "versioning"}


def is_text(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def matches(patterns, action):
    return any(fnmatchcase(action.lower(), pattern.lower()) for pattern in patterns)


def inventory_scopes():
    registry = environment_registry()
    return ("tenant", *(name for name, entry in registry["scopes"].items() if entry["enabled"]))


def inventory(root=ROOT, values_dir=None, *, documents=None, scopes=None):
    all_scopes = inventory_scopes()
    scopes = all_scopes if scopes is None else tuple(scopes)
    if scopes != all_scopes and (len(scopes) != 1 or scopes[0] not in all_scopes[1:]):
        raise ValueError("Unsupported inventory scope")
    registry = environment_registry()
    documents = documents if documents is not None else {
        scope: load_scope_domains(root, scope, values_file=values_dir / f"{scope}.yaml", require_values=True)
        if values_dir else load_config(root / "scopes" / (
            scope if scope == "tenant" else registry["scopes"][scope]["configuration_scope"]
        ))
        for scope in scopes
    }
    patterns = {"subscription_id": UUID, "resource_group_name": r"[A-Za-z0-9_.()-]{1,90}",
                "storage_account_name": r"[a-z0-9]{3,24}", "container_name": r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"}
    targets = []
    for scope in scopes:
        for stack in STACKS[:3] if scope == "tenant" else STACKS[3:]:
            storage_scope, key = binding(scope, stack)
            config = documents[storage_scope]["global"]
            detail = dict(config["state_backend"], subscription_id=config["subscription_id"])
            coordinates = {name: detail[name] if is_text(detail.get(name), pattern) and not detail[name].startswith("__")
                           else UNKNOWN for name, pattern in patterns.items()}
            resources = dependency_keys(scope, stack, documents[scope])
            targets.append({
                "id": f"{scope}/{stack}", "scope": scope, "stack": stack, "storage_scope": storage_scope,
                "backend": dict(coordinates, key=key),
                "dependencies": [
                    {"id": f"{scope}/{name}", "key": remote_key} for name, remote_key in sorted(resources.items())
                ],
                "potential_dependencies": [f"{scope}/{name}" for name in sorted(resources)],
                "network_cohort": f"network-dependencies-{scope}"
                if stack in {"network", "platform", "avd"} else None,
                "state_lock": f"tfstate-{scope}-{stack}",
                "identity_references": {"PLAN": f"{workflow_environment(scope, 'plan')}/ARM_CLIENT_ID_PLAN",
                                        "APPLY": f"{workflow_environment(scope, 'apply')}/ARM_CLIENT_ID_APPLY",
                                        "RUNNER_INITIALIZE": f"{scope}-runner-initialize/RUNNER_INITIALIZE_CLIENT_ID"
                                        if stack == "platform" else None,
                                        "RUNNER_DESTROY": f"{scope}-runner-destroy/RUNNER_DESTROY_CLIENT_ID"
                                        if stack == "platform" else None,
                                        "RECOVERY": UNKNOWN, "UNLOCK": UNKNOWN},
            })
    return {"source": "explicit_local_values" if values_dir else "repository_templates",
            "targets": targets}


def target_scopes(target):
    body = target["backend"]
    if UNKNOWN in body.values():
        return {}
    account = (f"/subscriptions/{body['subscription_id']}/resourceGroups/{body['resource_group_name']}"
               f"/providers/Microsoft.Storage/storageAccounts/{body['storage_account_name']}")
    return {"account": account.lower(), "container": f"{account}/blobServices/default/containers/{body['container_name']}".lower()}


def checked(value, keys):
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("Unexpected evidence fields")


def validate_export(export):
    checked(export, ("source_id", "collected_at", "coverage", "targets", "role_definitions", "assignments",
                     "deny_assignments", "groups"))
    if not is_text(export["source_id"], r"[A-Za-z0-9_.-]{1,64}"):
        raise ValueError("Invalid source identifier")
    timestamp(export["collected_at"])
    if any(not isinstance(export[name], list) for name in ("assignments", "deny_assignments")):
        raise ValueError("Invalid assignment inventory")
    checked(export["coverage"], ("assignments", "ancestry", "denies", "groups", "privileged_paths"))
    if any(type(value) is not bool for value in export["coverage"].values()):
        raise ValueError("Invalid evidence visibility")
    for rows, required in (
        (export["assignments"], ("principal_id", "principal_type", "scope", "role_id", "conditional")),
        (export["deny_assignments"], ("principal_id", "principal_type", "scope", "permissions",
                                     "exclude_ids", "do_not_apply_to_children")),
    ):
        for row in rows:
            checked(row, required)
            if (not is_text(row["principal_id"], UUID) or row["principal_id"] != row["principal_id"].lower()
                    or row["principal_type"] not in {"User", "Group", "ServicePrincipal", "ManagedIdentity", "Unknown", "AllPrincipals"}
                    or (row["principal_id"] == "00000000-0000-0000-0000-000000000000")
                    != (row["principal_type"] == "AllPrincipals")
                    or not (row["scope"] in {"/", UNKNOWN} or is_text(row["scope"], ARM_SCOPE))):
                raise ValueError("Invalid assignment identity or scope")
    for item in export["assignments"]:
        if (item["principal_type"] == "AllPrincipals" or not is_text(item["role_id"], UUID)
                or type(item["conditional"]) is not bool):
            raise ValueError("Invalid role assignment")
    for item in export["deny_assignments"]:
        if (type(item["do_not_apply_to_children"]) is not bool
                or not isinstance(item["exclude_ids"], list)
                or any(not is_text(value, UUID) or value != value.lower() for value in item["exclude_ids"])):
            raise ValueError("Invalid deny assignment")
        validate_permissions(item["permissions"])
    for role_id, role in export["role_definitions"].items():
        checked(role, ("name", "permissions"))
        if not is_text(role_id, UUID) or not is_text(role["name"], r"[A-Za-z0-9 _().-]{1,128}"):
            raise ValueError("Invalid role definition")
        validate_permissions(role["permissions"])
    for group_id, group in export["groups"].items():
        checked(group, ("complete", "members"))
        if (not is_text(group_id, UUID) or group_id != group_id.lower() or type(group["complete"]) is not bool
                or not isinstance(group["members"], dict)
                or any(not is_text(member, UUID) or member != member.lower()
                       or kind not in {"Group", "User", "ServicePrincipal", "ManagedIdentity", "Unknown"}
                       for member, kind in group["members"].items())):
            raise ValueError("Invalid group evidence")
    known_targets = {entry["id"] for entry in inventory()["targets"]}
    for target_id, target in export["targets"].items():
        checked(target, ("backend", "management_groups", "identities", "external_paths", "indirect_principals"))
        if (target_id not in known_targets
                or not isinstance(target["management_groups"], list)
                or any(not is_text(scope, r"/providers/Microsoft.Management/managementGroups/[A-Za-z0-9_.()-]+")
                       for scope in target["management_groups"])):
            raise ValueError("Invalid scope ancestry")
        checked(target["backend"], ("subscription_id", "resource_group_name", "storage_account_name", "container_name", "key"))
        if (not isinstance(target["identities"], dict) or not target["identities"].keys() <= set(OWNERS)
                or any(not is_text(value, UUID) or value != value.lower() for value in target["identities"].values())):
            raise ValueError("Invalid identity mapping")
        for identifier, indirect in target["indirect_principals"].items():
            checked(indirect, ("principal_type", "paths"))
            if (not is_text(identifier, UUID) or identifier != identifier.lower()
                    or indirect["principal_type"] not in {"User", "Group", "ServicePrincipal", "ManagedIdentity", "Unknown"}
                    or not isinstance(indirect["paths"], list) or not indirect["paths"]
                    or any(path not in INDIRECT_PATHS for path in indirect["paths"])):
                raise ValueError("Invalid indirect identity evidence")
        checked(target["external_paths"], EXTERNAL_FIELDS)
        if any(value is not None and type(value) is not bool for value in target["external_paths"].values()):
            raise ValueError("Invalid storage posture evidence")


def validate_permissions(permissions):
    if not isinstance(permissions, list):
        raise ValueError("Invalid role permissions")
    for permission in permissions:
        checked(permission, ("actions", "notActions", "dataActions", "notDataActions"))
        if any(not isinstance(values, list) or any(not is_text(value, CAMEL_ACTION) for value in values)
               for values in permission.values()):
            raise ValueError("Invalid action expression")


def location(scope, destination, ancestry):
    normalized = scope.lower()
    understood = (normalized == "/" or re.match(rf"^/subscriptions/{UUID.lower()}(?:/|$)", normalized)
                  or re.fullmatch(r"/providers/microsoft[.]management/managementgroups/[a-z0-9_.()-]+", normalized))
    if not understood or not destination:
        return UNKNOWN
    if normalized == destination:
        return "DIRECT"
    if normalized == "/" or destination.startswith(normalized + "/") or normalized in ancestry:
        return "INHERITED"
    return None


def group_members(groups, group_id, path=()):
    if group_id in path or group_id not in groups:
        return {}, False
    group = groups[group_id]
    complete = group["complete"]
    members = dict(group["members"])
    for member, kind in group["members"].items():
        if kind == "Group":
            nested, resolved = group_members(groups, member, (*path, group_id))
            members.update(nested)
            complete &= resolved
    return members, complete


def applies_to(export, principal, assignment):
    holder = assignment["principal_id"]
    if assignment["principal_type"] == "AllPrincipals" or holder == principal:
        return True
    if assignment["principal_type"] != "Group":
        return False
    members, complete = group_members(export["groups"], holder)
    return True if principal in members else False if complete else None


def grants(permissions, plane, action):
    included, excluded = ("dataActions", "notDataActions") if plane == "data" else ("actions", "notActions")
    return any(matches(block[included], action) and not matches(block[excluded], action) for block in permissions)


def exclusions(export, principal, ids):
    if principal in ids:
        return True
    for name in ids:
        if name not in export["groups"]:
            # Unknown exclusion IDs could identify groups, so a deny is uncertain.
            return None
        members, complete = group_members(export["groups"], name)
        if principal in members:
            return True
        if not complete:
            return None
    return False


def evaluate_action(export, principal, plane, action, destination, ancestry):
    if not principal or not destination:
        return UNKNOWN, []
    clear = export["coverage"]
    indeterminate = not all(clear.values())
    evidence = []
    granted = denied = possible_deny = False
    for item in export["assignments"]:
        inherited = location(item["scope"], destination, ancestry)
        applies = applies_to(export, principal, item)
        if inherited is None or applies is False:
            continue
        role = export["role_definitions"].get(item["role_id"])
        if role is not None and not grants(role["permissions"], plane, action):
            continue
        uncertain = applies is None or inherited == UNKNOWN or item["conditional"] or role is None
        indeterminate |= uncertain
        granted |= not uncertain
        evidence.append({"role_id": item["role_id"], "role": role["name"] if role else UNKNOWN,
                         "scope": item["scope"], "inheritance": inherited, "conditional": item["conditional"],
                         "via_principal": item["principal_id"], "source": "role_assignment"})
    for item in export["deny_assignments"]:
        inherited = location(item["scope"], destination, ancestry)
        applies = applies_to(export, principal, item)
        if (inherited is None or applies is False or not grants(item["permissions"], plane, action)
                or (item["do_not_apply_to_children"] and inherited == "INHERITED")):
            continue
        excluded = exclusions(export, principal, item["exclude_ids"])
        if excluded is True:
            continue
        uncertain = applies is None or inherited == UNKNOWN or excluded is None
        possible_deny |= uncertain
        denied |= not uncertain
        evidence.append({"role_id": None, "role": None, "scope": item["scope"], "inheritance": inherited,
                         "via_principal": item["principal_id"], "source": "deny_assignment"})
    if denied:
        return "DENIED", evidence
    if granted and not possible_deny and clear["denies"] and clear["ancestry"] and clear["groups"]:
        return "ALLOWED", evidence
    return (UNKNOWN if indeterminate or possible_deny else "DENIED"), evidence


def authorize_provisioner(export, *, scope, subscription, backend, principal, policy_status,
                          lock_verified, enforcement_attestation, role_template, now=None):
    """Evaluate existing and proposed provisioner access using supplied evidence.

    The policy enforcement attestation is an external assertion, not a live
    Azure policy test. Callers must keep the live gate until independently verified.
    """
    validate_export(export)
    now = now or datetime.now(timezone.utc)
    collected = timestamp(export["collected_at"])
    if not collected <= now <= collected + timedelta(minutes=15) or not all(export["coverage"].values()):
        raise ValueError("Incomplete or stale provisioner evidence")
    from deployment_contract import environment_registry
    if scope not in environment_registry()["scopes"] or not is_text(subscription, UUID) or not is_text(principal, UUID):
        raise ValueError("Invalid provisioner scope or identity")
    principal = principal.lower()
    target = export["targets"].get(f"{scope}/network")
    if not target or target["backend"]["subscription_id"].lower() != subscription.lower() or target["backend"]["resource_group_name"].lower() != backend.lower():
        raise ValueError("Provisioner evidence is not bound to the backend")
    expected_assignment = f"/subscriptions/{subscription}/providers/Microsoft.Authorization/policyAssignments/cicd-state-backend-rg-deny"
    if (not isinstance(policy_status, dict) or policy_status.get("status") != "POLICY_CONFIGURATION_VERIFIED"
            or policy_status.get("subscription", "").lower() != subscription.lower()
            or policy_status.get("backend_resource_group", "").lower() != backend.lower()
            or policy_status.get("assignment_id", "").lower() != expected_assignment.lower()
            or lock_verified is not True or not isinstance(enforcement_attestation, dict)
            or enforcement_attestation.get("effective") is not True
            or enforcement_attestation.get("assignment_id", "").lower() != expected_assignment.lower()
            or not collected <= timestamp(enforcement_attestation.get("verified_at")) <= now):
        raise ValueError("Backend protection is not independently attested")
    for holder in target["indirect_principals"]:
        if holder == principal or applies_to(export, principal, {"principal_id": holder, "principal_type": "Group"}) is not False:
            raise ValueError("Indirect privileged path is present or unresolved")
    allowed = {"Microsoft.Resources/subscriptions/resourceGroups/read", "Microsoft.Resources/subscriptions/resourceGroups/write"}
    if (set(role_template.get("Actions", [])) != allowed or role_template.get("NotActions") != []
            or role_template.get("DataActions") != [] or role_template.get("NotDataActions") != []):
        raise ValueError("Unexpected provisioner role permissions")
    projected = copy.deepcopy(export)
    projected_role = "ffffffff-ffff-ffff-ffff-ffffffffffff"
    if projected_role in projected["role_definitions"]:
        raise ValueError("Projected role identifier collision")
    projected["role_definitions"][projected_role] = {"name": "Projected provisioner", "permissions": [{
        "actions": role_template["Actions"], "notActions": [], "dataActions": [], "notDataActions": []}]}
    projected["assignments"].append({"principal_id": principal, "principal_type": "ServicePrincipal",
                                    "scope": f"/subscriptions/{subscription}", "role_id": projected_role, "conditional": False})
    scopes = target_scopes({"backend": target["backend"]})
    rg = f"/subscriptions/{subscription}/resourceGroups/{backend}".lower()
    subscription_scope = f"/subscriptions/{subscription}".lower()
    forbidden = {
        subscription_scope: ["Microsoft.Authorization/roleAssignments/write", "Microsoft.Authorization/roleAssignments/delete",
                             "Microsoft.Authorization/roleDefinitions/write", "Microsoft.Authorization/policyDefinitions/write",
                             "Microsoft.Authorization/policyDefinitions/delete", "Microsoft.Authorization/policyAssignments/write",
                             "Microsoft.Authorization/policyAssignments/delete", "Microsoft.Authorization/policyExemptions/write",
                             "Microsoft.Authorization/policyExemptions/delete", "Microsoft.Authorization/elevateAccess/action",
                             "Microsoft.Resources/deploymentStacks/write", "Microsoft.Resources/deployments/write",
                             "Microsoft.Authorization/roleEligibilityScheduleRequests/write",
                             "Microsoft.Authorization/roleAssignmentScheduleRequests/write",
                             "Microsoft.Authorization/policySetDefinitions/write"],
        rg: ["Microsoft.Resources/subscriptions/resourceGroups/delete", "Microsoft.Authorization/locks/delete",
             "Microsoft.Authorization/locks/write", "Microsoft.Authorization/policyAssignments/write",
             "Microsoft.Authorization/policyAssignments/delete", "Microsoft.Authorization/policyExemptions/write",
             "Microsoft.Authorization/policyExemptions/delete", "Microsoft.Authorization/roleAssignments/write"],
        scopes["account"]: ["Microsoft.Storage/storageAccounts/delete", "Microsoft.Storage/storageAccounts/write",
                            "Microsoft.Storage/storageAccounts/listKeys/action"],
        scopes["container"]: ["Microsoft.Storage/storageAccounts/blobServices/containers/delete"],
    }
    ancestry = [entry.lower() for entry in target["management_groups"]]
    escalation = ["Microsoft.Authorization/roleAssignments/write", "Microsoft.Authorization/roleAssignments/delete",
                  "Microsoft.Authorization/roleDefinitions/write", "Microsoft.Authorization/policyAssignments/write",
                  "Microsoft.Authorization/policyAssignments/delete", "Microsoft.Authorization/policyExemptions/write",
                  "Microsoft.Authorization/policyExemptions/delete", "Microsoft.Authorization/locks/write",
                  "Microsoft.Authorization/locks/delete"]
    for evidence in (export, projected):
        for destination, actions in forbidden.items():
            for action in set(actions + escalation):
                result, _ = evaluate_action(evidence, principal, "management", action, destination, ancestry)
                if result != "DENIED":
                    raise ValueError(f"Provisioner permission is not denied: {action}")
        result, _ = evaluate_action(evidence, principal, "data", f"{BLOB}/delete", scopes["container"], ancestry)
        if result != "DENIED":
            raise ValueError("Provisioner State deletion is not denied")
    return {"status": "PROVISIONER_AUTHORIZATION_REVIEWED", "principal": principal, "subscription": subscription}


def actionable_permissions(export, principal, scopes, ancestry, external):
    operations = {}
    for operation, (plane, level, actions) in PERMISSIONS.items():
        evaluations = [evaluate_action(export, principal, plane, action, scopes.get(level), ancestry)
                       for action in actions]
        states = [status for status, _ in evaluations]
        rbac = "ALLOWED" if "ALLOWED" in states else UNKNOWN if UNKNOWN in states else "DENIED"
        bypasses = {"shared_key", "account_sas", "service_sas", "user_delegation_sas", "stored_access_policy",
                    "hierarchical_namespace", "local_users_sftp", "nfs", "object_replication_state_writes"}
        if operation in READ:
            bypasses.add("public_container")
        boundary = plane == "data" or operation in {"undelete_blob", "change_container_policy", "delete_container"}
        result = UNKNOWN if boundary and rbac == "DENIED" and any(external[key] is not False for key in bypasses) else rbac
        operations[operation] = {
            "result": result, "rbac": rbac, "confidence": UNKNOWN if result == UNKNOWN else "INFERRED",
            "actions": list(actions), "scope": scopes.get(level, UNKNOWN),
            "assignments": [item for _, evidence in evaluations for item in evidence],
        }
    source, destination = (operations[name]["result"] for name in ("read_versions", "restore_copy_destination"))
    result = "DENIED" if "DENIED" in {source, destination} else UNKNOWN if UNKNOWN in {source, destination} else "ALLOWED"
    operations["restore_version_copy"] = {
        "result": result, "confidence": UNKNOWN if result == UNKNOWN else "INFERRED",
        "requires": ["read_versions", "restore_copy_destination"], "scope": scopes.get("container", UNKNOWN),
    }
    return operations


def assess(data, export, assessed_at):
    entries = {target["id"]: target for target in data["targets"]}
    bound_identities = {
        name: export["targets"][name]["identities"] for name, target in entries.items()
        if target_scopes(target) and export["targets"].get(name, {}).get("backend") == target["backend"]
    }
    all_responsibilities = {}
    for identities in bound_identities.values():
        for role, identifier in identities.items():
            all_responsibilities.setdefault(identifier, set()).add(role)
    matrix = []
    for target in entries.values():
        scopes = target_scopes(target)
        raw = export["targets"].get(target["id"], {})
        bound = raw if scopes and raw and raw["backend"] == target["backend"] else {}
        external = bound.get("external_paths", dict.fromkeys(EXTERNAL_FIELDS))
        ancestry = {name.lower() for name in bound.get("management_groups", [])}
        principals = {}
        unresolved = []
        for role in OWNERS:
            if role.startswith("RUNNER_") and not target["identity_references"].get(role):
                continue
            identifier = bound.get("identities", {}).get(role)
            if identifier:
                principals.setdefault(identifier, {"type": "Unknown", "responsibilities": []})["responsibilities"].append(role)
            elif role in {"PLAN", "APPLY", "RECOVERY", "UNLOCK", "RUNNER_INITIALIZE", "RUNNER_DESTROY"}:
                unresolved.append(role)
        for assignment in export["assignments"] + export["deny_assignments"] if bound else []:
            if location(assignment["scope"], scopes["container"], ancestry) is None:
                continue
            kind = assignment["principal_type"]
            identifier = assignment["principal_id"]
            if kind != "AllPrincipals":
                principals.setdefault(identifier, {"type": kind, "responsibilities": []})["type"] = kind
            if kind == "Group":
                members, complete = group_members(export["groups"], identifier)
                if not complete:
                    unresolved.append("GROUP_MEMBERSHIP")
                for member, member_type in members.items():
                    principals.setdefault(member, {"type": member_type, "responsibilities": []})
        for identifier, indirect in bound.get("indirect_principals", {}).items():
            row = principals.setdefault(identifier, {"type": indirect["principal_type"], "responsibilities": []})
            row["indirect_paths"] = sorted(set(indirect["paths"]))
        for consumer in entries.values():
            if target["id"] not in {dependency["id"] for dependency in consumer["dependencies"]}:
                continue
            consumer_export = export["targets"].get(consumer["id"], {})
            for role in ("PLAN", "APPLY"):
                identifier = consumer_export.get("identities", {}).get(role)
                if (identifier and consumer_export.get("backend") == consumer["backend"]
                        and target_scopes(consumer)):
                    principals.setdefault(identifier, {"type": "Unknown", "responsibilities": []})[
                        "responsibilities"].append(f"DEPENDENCY_{role}")
                else:
                    unresolved.append(f"DEPENDENCY_{role}")

        if not bound:
            unresolved.append("EXACT_TARGET_EXPORT")
        unresolved.extend(f"COVERAGE_{name.upper()}" for name, known in export["coverage"].items() if not known)
        for name, value in external.items():
            if value is None:
                unresolved.append(f"POSTURE_{name.upper()}")
            elif value and name in BYPASS:
                unresolved.append(f"EXTERNAL_PATH_{name.upper()}")

        rows = []
        for identifier, principal in sorted(principals.items()):
            operations = actionable_permissions(export, identifier, scopes, ancestry, external)
            allowed = {name for name, operation in operations.items() if operation["result"] == "ALLOWED"}
            responsibilities = set(principal["responsibilities"])
            blockers = []
            if principal.get("indirect_paths"):
                blockers.append("INDIRECT_ACCESS_PATH")
            if principal["type"] == "Unknown":
                blockers.append("PRINCIPAL_TYPE_UNKNOWN")
            if any(row["result"] == UNKNOWN for row in operations.values()):
                blockers.append("EFFECTIVE_ACCESS_UNKNOWN")
            if responsibilities & {"PLAN", "APPLY"} and principal["type"] not in {"ServicePrincipal", "ManagedIdentity"}:
                blockers.append("DEPLOYMENT_PRINCIPAL_TYPE")
            if "PLAN" in responsibilities and ("read_blob" not in allowed or allowed - READ):
                blockers.append("PLAN_PERMISSION_BOUNDARY")
            if "APPLY" in responsibilities and (
                not {"read_blob", "overwrite_blob", "lease_acquire", "lease_release"} <= allowed
                or allowed - (READ | LEASE | {"create_blob", "overwrite_blob", "restore_copy_destination", "restore_version_copy"})
            ):
                blockers.append("APPLY_PERMISSION_BOUNDARY")
            if "APPLY" in responsibilities and {"restore_version_copy", "lease_break"} & allowed:
                blockers.append("APPLY_SHARED_WRITE_ACTION_REQUIRES_ISOLATION_EVIDENCE")
            routine, privileged = {"PLAN", "APPLY"}, {"RECOVERY", "UNLOCK", "RUNNER_INITIALIZE", "RUNNER_DESTROY"}
            all_roles = all_responsibilities.get(identifier, set())
            if (all_roles & routine and all_roles & privileged
                    or len(all_roles & routine) > 1 or len(all_roles & privileged) > 1):
                blockers.append("IDENTITIES_NOT_SEPARATE")
            if "UNLOCK" in responsibilities and allowed & ADMIN:
                blockers.append("UNLOCK_STORAGE_ADMIN")
            if responsibilities & {"DEPENDENCY_PLAN", "DEPENDENCY_APPLY"} and (
                "read_blob" not in allowed or ("APPLY" not in responsibilities and allowed - READ)
            ):
                blockers.append("NETWORK_DEPENDENCY_PERMISSION_BOUNDARY")
            approved_roles = routine | privileged | {"DEPENDENCY_PLAN", "DEPENDENCY_APPLY"}
            if not responsibilities & approved_roles and allowed - READ:
                blockers.append("EXTERNAL_WRITER_OR_ADMIN")
            if responsibilities & {"RECOVERY", "UNLOCK", "RUNNER_INITIALIZE", "RUNNER_DESTROY"} and allowed - READ:
                blockers.append("PRIVILEGED_MUTATION_REQUIRES_FREEZE_EVIDENCE")
            rows.append(dict(principal, object_id=identifier, operations=operations, blockers=blockers))

        for role in OWNERS:
            if role.startswith("RUNNER_") and not target["identity_references"].get(role):
                continue
            if not any(role in row["responsibilities"] for row in rows):
                rows.append({"object_id": UNKNOWN, "type": "Unknown", "responsibilities": [role],
                             "operations_profile": "unresolved_principal",
                             "blockers": ["PRINCIPAL_UNRESOLVED"]})
                unresolved.append(f"PRINCIPAL_{role}")
        matrix.append({
            "id": target["id"], "backend": target["backend"], "dependencies": target["dependencies"],
            "scope": scopes.get("container", UNKNOWN), "source": export["source_id"],
            "collected_at": export["collected_at"], "assessed_at": assessed_at, "external_paths": external,
            "principals": rows, "unresolved": sorted(set(unresolved)),
            "blocked": bool(unresolved or any(row["blockers"] for row in rows)),
        })
    return {
        "source": export["source_id"], "assessed_at": assessed_at, "targets": matrix,
        "operation_profiles": {"unresolved_principal": {
            "result": UNKNOWN, "confidence": UNKNOWN, "operations": sorted(PERMISSIONS) + ["restore_version_copy"],
        }},
        "status": "BLOCKED" if any(target["blocked"] for target in matrix) else "OFFLINE_REVIEWABLE",
        "live_validation": "NOT_TESTED",
        "required_visibility": [
            "Microsoft.Authorization/roleAssignments/read", "Microsoft.Authorization/roleDefinitions/read",
            "Microsoft.Authorization/denyAssignments/read", "Microsoft.Management/managementGroups/read",
            "Microsoft.Storage/storageAccounts/read", "Microsoft.Storage/storageAccounts/blobServices/read",
            "Microsoft.Storage/storageAccounts/blobServices/containers/read",
            "Microsoft.Storage/storageAccounts/managementPolicies/read",
            "Microsoft.Network/privateEndpoints/read", "Microsoft.Network/privateDnsZones/read",
            "Directory transitive group membership, service principal IDs and eligible/PIM assignments",
            "Redacted SAS, stored access policy, network, DNS and administrator access-path evidence",
        ],
    }


def empty_export():
    return {"source_id": "repository_only", "collected_at": None,
            "coverage": dict.fromkeys(("assignments", "ancestry", "denies", "groups", "privileged_paths"), False),
            "targets": {}, "role_definitions": {}, "assignments": [], "deny_assignments": [], "groups": {}}


def write_evidence(path, data, check):
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if check:
        if path.read_text(encoding="ascii") != payload:
            raise ValueError("Checked-in evidence differs from repository assessment")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorize-provisioner", action="store_true", help="Review the provisioner request from stdin")
    parser.add_argument("--export", type=Path, help="Sanitized Azure evidence, supplied as a local JSON file")
    parser.add_argument("--values-dir", type=Path, help="Explicit directory of authorized local scope values")
    parser.add_argument("--scope", help="Assess one enabled workload scope")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--at", help="UTC evaluation time, required for reproducible CI checks")
    parser.add_argument("--check", action="store_true", help="Verify the repository-only baseline byte for byte")
    args = parser.parse_args()
    if args.authorize_provisioner:
        try:
            request = strict_json(sys.stdin.read())
            evidence = strict_json(Path(request["evidence_file"]).read_bytes())
            template = strict_json((ROOT / "bootstrap" / "resource-group-provisioner-role.json").read_bytes())
            result = authorize_provisioner(evidence["export"], scope=request["scope"],
                subscription=request["subscription"], backend=request["backend"], principal=request["principal"],
                policy_status=request["policy_status"], lock_verified=request["lock_verified"],
                enforcement_attestation=evidence["policy_enforcement"], role_template=template)
            print(json.dumps(result, separators=(",", ":")))
            return 0
        except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError):
            parser.exit(1, "Provisioner authorization rejected incomplete or unsafe evidence.\n")
    if args.check and (args.export or args.values_dir or not args.at):
        parser.error("--check requires --at and the repository-only baseline")
    if args.scope and (args.check or not args.values_dir):
        parser.error("--scope requires --values-dir and cannot check the baseline")
    baseline = ROOT / "docs" / "evidence" / "security"
    if (args.export or args.values_dir) and (args.output is None or args.output.resolve() == baseline.resolve()):
        parser.error("Resolved assessment requires an explicit non-baseline output directory")
    output = args.output or baseline
    try:
        moment = args.at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        timestamp(moment)
        data = inventory(values_dir=args.values_dir, scopes=(args.scope,) if args.scope else None)
        export = empty_export()
        if args.export:
            export = strict_json(args.export.read_bytes())
            validate_export(export)
            if timestamp(export["collected_at"]) > timestamp(moment):
                raise ValueError("Export collected in the future")
        matrix = assess(data, export, moment)
        write_evidence(output / "state-target-inventory.json", data, args.check)
        write_evidence(output / "state-permission-matrix.json", matrix, args.check)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError):
        parser.exit(1, "Azure evidence assessment rejected invalid input or baseline drift.\n")
    print(f"Offline Azure evidence: {matrix['status']}. No live permissions validated.")
    return 0 if args.check or matrix["status"] != "BLOCKED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
