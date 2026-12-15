"""Check placeholder syntax, AVD template fields and the hybrid identity contract."""

from ipaddress import ip_network
from itertools import combinations
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import yaml

from environment_config import load_config
from gallery_config import validate_managed_gallery
from network_security import validate_central_private_dns
from scope_values import ROOT, load_scope_domains


TOKEN = re.compile(r"__[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*__")
TECHNICAL = {
    "location", "vm_size", "os_disk_type", "storage_sku", "replication_storage_sku", "sku_tier",
    "compute_tier", "count", "mode", "join_type", "egress_mode", "restore_point_frequency_hours",
    "address_prefixes", "address_space", "subnet_prefix", "time_zone", "days_of_week",
}
SECURITY = ("secure_boot_enabled", "trusted_launch_enabled", "encryption_at_host_enabled")
GUID = r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"
VAULT_ID = rf"/subscriptions/{GUID}/resourceGroups/[\w.()-]+/providers/Microsoft.KeyVault/vaults/([a-zA-Z0-9-]+)"
SCHEDULE = {"name", "days_of_week", "ramp_up_start_time", "ramp_up_load_balancing_algorithm",
            "ramp_up_minimum_hosts_percent", "ramp_up_capacity_threshold_percent", "peak_start_time",
            "peak_load_balancing_algorithm", "ramp_down_start_time", "ramp_down_load_balancing_algorithm",
            "ramp_down_minimum_hosts_percent", "ramp_down_force_logoff_users", "ramp_down_wait_time_minutes",
            "ramp_down_notification_message", "ramp_down_capacity_threshold_percent", "ramp_down_stop_hosts_when",
            "off_peak_start_time", "off_peak_load_balancing_algorithm"}
GUID_PATTERN = re.compile(GUID)


def validate_pim_block(settings, label, *, group=False, directory=False, azure=False):
    def canonical(value):
        return value.casefold() if isinstance(value, str) else value

    if "enabled" not in settings:
        return
    if settings.get("enabled") is False:
        return
    if type(settings.get("enabled")) is not bool:
        raise ValueError(f"{label}: enabled must be boolean")
    if settings.get("enabled") is not True:
        return
    if not settings.get("license_verified") or not settings.get("authorization_verified"):
        raise ValueError(f"{label}: verified licensing and privileged authorization are required")
    for key in ("controlled_principal_ids", "controlled_group_ids"):
        values = settings.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or not GUID_PATTERN.fullmatch(value) for value in values):
            raise ValueError(f"{label}: {key} must contain Entra object IDs")
    if directory:
        eligible_assignments = settings.get("eligible_assignments", {})
        active_assignments = settings.get("active_assignments", {})
        policies = settings.get("policies", {})
        if not all(isinstance(value, dict) for value in (eligible_assignments, active_assignments, policies)):
            raise ValueError(f"{label}: assignments and policies must be mappings")
        for key, assignment in eligible_assignments.items():
            if assignment.get("enabled", True) is not False and not (
                assignment.get("role_definition_id") or assignment.get("role_definition_ref")
            ):
                raise ValueError(f"{label}.{key}: role_definition_id or role_definition_ref is required")
        active_owners = []
        for key, assignment in active_assignments.items():
            if assignment.get("enabled", True) is False:
                continue
            if not (assignment.get("role_definition_id") or assignment.get("role_definition_ref")):
                raise ValueError(f"{label}.{key}: role_definition_id or role_definition_ref is required")
            if bool(assignment.get("duration")) == bool(assignment.get("end_date_time")):
                raise ValueError(f"{label}.{key}: exactly one duration or end_date_time is required")
            if bool(assignment.get("ticket_number")) != bool(assignment.get("ticket_system")):
                raise ValueError(f"{label}.{key}: ticket_number and ticket_system must be supplied together")
            active_owners.append(tuple(canonical(assignment.get(name)) for name in (
                "role_definition_id", "role_definition_ref", "principal_id", "directory_scope_id"
            )))
        if len(active_owners) != len(set(active_owners)):
            raise ValueError(f"{label}: duplicate active assignment configuration")
        policy_owners = []
        controlled = {
            value.casefold()
            for setting in ("controlled_principal_ids", "controlled_group_ids")
            for value in settings.get(setting, [])
        }
        for key, policy in policies.items():
            if policy.get("enabled", True) is False:
                continue
            if not (policy.get("role_definition_id") or policy.get("role_definition_ref")):
                raise ValueError(f"{label}.{key}: role_definition_id or role_definition_ref is required")
            activation = policy.get("activation", {})
            if activation.get("require_approval") and not activation.get("approvers"):
                raise ValueError(f"{label}.{key}: approval requires at least one approver")
            if activation.get("require_mfa") and activation.get("authentication_context"):
                raise ValueError(f"{label}.{key}: MFA and authentication context are mutually exclusive")
            if any(approver.get("object_id", "").casefold() in controlled
                   for approver in activation.get("approvers", [])):
                raise ValueError(f"{label}.{key}: approval cannot use a controlled principal or group")
            policy_owners.append(canonical(policy.get("role_definition_id") or policy.get("role_definition_ref")))
        if len(policy_owners) != len(set(policy_owners)):
            raise ValueError(f"{label}: conflicting role management policies")
        return
    assignments = settings.get("assignments", {})
    policies = settings.get("policies", {})
    if not isinstance(assignments, dict) or not isinstance(policies, dict):
        raise ValueError(f"{label}: assignments and policies must be mappings")
    owners = []
    for key, assignment in assignments.items():
        if assignment.get("enabled", True) is False:
            continue
        kind = assignment.get("assignment_kind")
        if kind not in {"eligible", "active"}:
            raise ValueError(f"{label}.{key}: assignment_kind must be eligible or active")
        if group:
            identity = (
                str(assignment.get("group_id") or assignment.get("group_ref")),
                assignment.get("assignment_type"),
                assignment.get("principal_id"),
                kind,
            )
            if assignment.get("assignment_type") not in {"member", "owner"}:
                raise ValueError(f"{label}.{key}: assignment_type must be member or owner")
        elif azure:
            identity = (
                assignment.get("scope"),
                assignment.get("role_definition_id") or assignment.get("role_definition_ref"),
                assignment.get("principal_id"),
                kind,
            )
        else:
            identity = ()
        owners.append(tuple(canonical(value) for value in identity))
    if len(owners) != len(set(owners)):
        raise ValueError(f"{label}: duplicate assignment configuration")
    policy_owners = []
    for key, policy in policies.items():
        if policy.get("enabled", True) is False:
            continue
        activation = policy.get("activation", {})
        if activation.get("require_approval") and not activation.get("approvers"):
            raise ValueError(f"{label}.{key}: approval requires at least one approver")
        controlled = {
            value.casefold()
            for setting in ("controlled_principal_ids", "controlled_group_ids")
            for value in settings.get(setting, [])
        }
        if any(approver.get("object_id", "").casefold() in controlled
               for approver in activation.get("approvers", [])):
            raise ValueError(f"{label}.{key}: approval cannot use a controlled principal or group")
        if activation.get("require_mfa") and activation.get("authentication_context"):
            raise ValueError(f"{label}.{key}: MFA and authentication context are mutually exclusive")
        if group:
            policy_owners.append((
                canonical(policy.get("group_id") or policy.get("group_ref")),
                canonical(policy.get("role_id")),
            ))
        elif azure:
            policy_owners.append((
                canonical(policy.get("scope")),
                canonical(policy.get("role_definition_id") or policy.get("role_definition_ref")),
            ))
    if len(policy_owners) != len(set(policy_owners)):
        raise ValueError(f"{label}: conflicting role management policies")


def validate_pim_configuration(document):
    identity = document.get("stacks", {}).get("identity", {})
    security = document.get("stacks", {}).get("security", {})
    platform = document.get("platform_ops", {}).get("governance", {}).get("pim", {})
    validate_pim_block(identity.get("pim_for_groups", {}), "identity.pim_for_groups", group=True)
    validate_pim_block(security.get("pim", {}), "security.pim", directory=True)
    validate_pim_block(platform, "platform_ops.governance.pim", azure=True)


def audit_placeholders(value, path=()):
    if isinstance(value, dict):
        for key, item in value.items():
            audit_placeholders(str(key), path + (str(key),))
            audit_placeholders(item, path + (str(key),))
    elif isinstance(value, list):
        for item in value:
            audit_placeholders(item, path)
    elif isinstance(value, str) and "__" in value:
        if "__" in TOKEN.sub("", value):
            raise ValueError(f"Malformed placeholder at {'.'.join(path)}")
        if path and (path[-1] in TECHNICAL or any(key.endswith("region_short_codes") for key in path)
                     or path[-1].endswith("_start_time")):
            raise ValueError(f"Technical setting must be explicit at {'.'.join(path)}")


def validate_identity(identity):
    if type(identity["enabled"]) is not bool or identity["mode"] not in {"cloud_only", "entra_connect_sync", "cloud_sync"}:
        raise ValueError("Invalid hybrid identity mode or enabled flag")
    if type(identity["kerberos_cloud_trust_enabled"]) is not bool:
        raise ValueError("Cloud Kerberos Trust flag must be boolean")
    if not identity["enabled"]:
        return
    vault = re.fullmatch(VAULT_ID, identity["domain_join_vault_id"], re.I)
    secret = urlsplit(identity["domain_join_secret_uri"])
    if (identity["mode"] == "cloud_only" or not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", identity["ad_domain_name"])
            or not identity["default_ou_path"].upper().startswith("OU=") or ",DC=" not in identity["default_ou_path"].upper()
            or not re.fullmatch(r"[^@\s]+@[^@\s]+", identity["domain_join_user"])
            or not vault or secret.scheme != "https" or secret.netloc.lower() != vault[1].lower() + ".vault.azure.net"
            or secret.query or secret.fragment or not re.fullmatch(r"/secrets/[A-Za-z0-9-]+/[a-fA-F0-9]{32}", secret.path)):
        raise ValueError("Hybrid identity requires a synchronized AD domain, OU, delegated user and a matching versioned Key Vault URI")


def validate_join(settings, identity, *, active, w365=False):
    join = settings.get("join_type", "entra_id")
    if join not in ({"entra_id", "hybrid_ad"} if w365 else {"entra_id", "hybrid_ad", "active_directory"}):
        raise ValueError("Unsupported join_type")
    if active and join == "hybrid_ad":
        if not identity.get("enabled"):
            raise ValueError("Hybrid join requires enabled tenant hybrid_identity")
        validate_identity(identity)
        if w365 and not re.fullmatch(GUID, settings.get("external_network_connection_id") or ""):
            raise ValueError("Hybrid W365 requires an existing hybrid Azure Network Connection UUID")


def validate_avd(avd, identity):
    for pools in (avd.get("hostpools") or {}).values():
        for pool in (pools or {}).values():
            hosts = pool.get("session_hosts") or {}
            if "enabled" in hosts and (type(hosts["enabled"]) is not bool or any(k not in hosts for k in (
                    "count", "vm_size", "os_disk_type", "trusted_launch_enabled", "encryption_at_host_enabled",
                    "subnet_ref", "join_type", "vm_login_role", "image_source"))):
                raise ValueError("Explicit session_hosts requires the complete host template")
            for key in SECURITY:
                if key in hosts and type(hosts[key]) is not bool:
                    raise ValueError(f"{key} must be boolean")
            active = pool.get("enabled") and hosts.get("enabled", True) and hosts.get("count", 0) > 0
            validate_join(hosts, identity, active=active)
            if active and hosts.get("join_type") == "hybrid_ad" and re.search(
                r"(?:targetisaadjoined|enablerdsaadauth):i:1", pool.get("custom_rdp_properties") or "", re.I
            ):
                raise ValueError("Remove Cloud-only custom RDP authentication flags for hybrid hosts")
            files = pool.get("fslogix") or {}
            if "storage_sku" in files and files["storage_sku"] not in {"Standard_LRS", "Standard_ZRS", "Premium_LRS", "Premium_ZRS"}:
                raise ValueError("Unsupported FSLogix storage SKU")
            for schedule in (pool.get("scaling_plan") or {}).get("schedules", []):
                if not SCHEDULE <= schedule.keys():
                    raise ValueError("Incomplete AVD autoscale schedule")


def validate_enterprise_ai(platform, network, region, subnet_region_short_codes=None):
    defaults = platform["ai"]
    instances = defaults.get("instances")
    services = (
        {key: {**defaults, **settings} for key, settings in instances.items()}
        if instances else {"default": defaults}
    )
    for key, ai in services.items():
        instance_region = region
        if "/" in key and subnet_region_short_codes:
            instance_region = next((candidate for candidate, code in subnet_region_short_codes.items()
                                    if code == key.split("/", 1)[0]), region)
        validate_ai_service(platform, network, instance_region, key, ai)


def validate_ai_service(platform, network, region, key, ai):
    kind = ai.get("kind", "combined")
    for name in ("enabled", "public_network_access_enabled", "local_auth_enabled"):
        if type(ai.get(name)) is not bool:
            raise ValueError(f"ai.{name} must be a boolean")
    if kind == "combined":
        search_enabled = ai.get("search_enabled", True)
        if type(search_enabled) is not bool:
            raise ValueError("ai.search_enabled must be a boolean")
    else:
        search_enabled = kind == "search"
    if any(ai.get(setting, False) is not False for setting in (
            "public_network_access_enabled", "local_auth_enabled",
            "search_public_network_access_enabled", "search_local_auth_enabled")):
        raise ValueError("Enterprise AI requires private access and Microsoft Entra authentication")
    references = [
        ai.get("openai_private_endpoint_subnet_ref", ai.get("private_endpoint_subnet_ref")),
        ai.get("search_private_endpoint_subnet_ref", ai.get("private_endpoint_subnet_ref")),
    ]
    for reference_name, reference in enumerate(references):
        if ((kind == "openai" and reference_name == 1) or (kind == "search" and reference_name == 0)
                or (reference_name == 1 and not search_enabled)):
            continue
        if not isinstance(reference, str) or reference.count(".") != 1:
            raise ValueError("Each AI endpoint subnet reference must be spoke.subnet")
        spoke, subnet = reference.split(".")
        managed = network["spokes"][region][spoke]
        if subnet not in managed["subnets"]:
            raise ValueError("AI endpoint subnet must exist in the configured spoke")
        external = network.get("external_runner_spokes", {}).get(f"spokes.{region}.{spoke}", {})
        if ai["enabled"] and (not platform["enabled"] or not (
                managed["enabled"] or subnet in external.get("subnets", []))):
            raise ValueError("Active AI requires active Platform Ops and an available Network state subnet")
    if ai.get("openai_sku_name", "S0") != "S0" or (search_enabled and ai.get("search_sku", "basic") not in {
            "basic", "standard", "standard2", "standard3", "storage_optimized_l1", "storage_optimized_l2"}):
        raise ValueError("Select a supported OpenAI tier and a Search tier with Private Link")
    if ai.get("search_semantic_sku") not in {None, "free", "standard"}:
        raise ValueError("Invalid Search semantic ranker tier")
    search_principals = ai.get("search_index_reader_principal_ids", [])
    if not isinstance(search_principals, list) or not all(re.fullmatch(GUID, item) for item in search_principals):
        raise ValueError("Search Index Data Reader assignments require Entra object IDs")
    diagnostics = ai.get("search_diagnostics_enabled", False)
    if type(diagnostics) is not bool or (ai["enabled"] and search_enabled and diagnostics
                                        and not platform["logging"]["enabled"]):
        raise ValueError("Search diagnostics require enabled Platform Ops logging")
    role = ai.get("rbac_assignments", {"role": "Cognitive Services OpenAI User", "principal_ids": []})
    if role["role"] != "Cognitive Services OpenAI User" or not isinstance(role["principal_ids"], list):
        raise ValueError("Use the Cognitive Services OpenAI User role with a principal ID list")
    if ai["enabled"] and not all(re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", x)
                                 for x in role["principal_ids"]):
        raise ValueError("Active AI requires valid Entra object IDs")
    for model, settings in ai.get("deployments", {}).items():
        if (type(settings["enabled"]) is not bool or type(settings["capacity"]) is not int
                or settings["capacity"] <= 0 or settings["sku_name"] not in
                {"Standard", "GlobalStandard", "DataZoneStandard", "ProvisionedManaged"}
                or not all(isinstance(settings[key], str) and settings[key].strip()
                           for key in ("model_version", "rai_policy_name"))):
            raise ValueError(f"Invalid deployment settings for {model}")


def audit_yaml_documentation(path):
    text = path.read_text(encoding="ascii")
    if "\t" in text:
        raise ValueError("Use spaces throughout environment YAML files")
    lines = text.splitlines()
    border = "# " + "=" * 78
    if (len(lines) < 4 or lines[0] != border or lines[3] != border or len(lines[1]) != 80
            or len(lines[2]) != 80 or not re.fullmatch(r"# === .+ \(STACK: [a-z0-9-]+\) +===", lines[1])
            or not re.fullmatch(r"# === Purpose: .+ +===", lines[2])):
        raise ValueError("Start with the four-line scope, stack, and purpose banner")
    sections = 0
    for index, line in enumerate(lines):
        section = re.fullmatch(r"( *)# --- (\d+)\. .+ +---", line)
        if section:
            sections += 1
            indent, number = section.groups()
            separator = indent + "# " + "-" * 78
            if (int(number) != sections or len(line) - len(indent) != 80
                    or lines[index - 1:index] != [separator] or lines[index + 1:index + 2] != [separator]):
                raise ValueError(f"Invalid three-line section heading at line {index + 1}")
    if not sections:
        raise ValueError("Include a numbered three-line section heading")

    def visit(node):
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                if ((isinstance(value, yaml.MappingNode) and value.value)
                        or (isinstance(value, yaml.SequenceNode) and any(isinstance(item, yaml.MappingNode) for item in value.value))):
                    visit(value)
                    continue
                line = lines[key.start_mark.line]
                metadata = line.partition(" | Options: ")[2].strip()
                if not metadata or metadata.lower() in {
                    "configured mapping", "environment-specific value", "supported regional skus",
                }:
                    raise ValueError(f"Line {key.start_mark.line + 1}: document concrete options for {key.value}")
                visit(value)
        elif isinstance(node, yaml.SequenceNode):
            for item in node.value:
                visit(item)

    visit(yaml.compose(text))


def validate_vnet_overlap(documents):
    spaces = []
    for scope, document in documents.items():
        validate_central_private_dns(document, ("02", "03", "04"))
        for kind in ("hubs", "spokes"):
            for region, networks in document["network"][kind].items():
                for name, network in networks.items():
                    label = f"{scope}.{kind}.{region}.{name}"
                    spaces.extend((label, ip_network(prefix)) for prefix in network["address_space"])
    for (left, source), (right, target) in combinations(spaces, 2):
        same_role_across_scopes = left != right and left.split(".", 1)[1] == right.split(".", 1)[1]
        if source.overlaps(target) and not (same_role_across_scopes and source == target):
            raise ValueError(f"Overlapping VNet ranges: {left} {source} and {right} {target}")


def main(resolved=None):
    root = Path("scopes")
    files = sorted(root.rglob("*.yaml"), key=lambda p: (p.name[:2], str(p)))
    for path in files:
        try:
            audit_yaml_documentation(path)
            audit_placeholders(load_config(path))
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    tenant = load_config(root / "global.yaml", root / "tenant")
    selected = resolved["global"]["environment"] if resolved else None
    if selected == "tenant":
        tenant = resolved
    elif selected:
        tenant = load_scope_domains(ROOT, "tenant", test_preparation=True)
    identity = tenant["stacks"]["identity"].get("identity", {}).get("hybrid_identity", {})
    validate_pim_configuration(tenant)
    if identity:
        validate_identity(identity)
    naming = tenant["tenant"]["naming_standards"]
    codes = naming["region_short_codes"]
    subnet_codes = naming.get("subnet_region_short_codes")
    if not isinstance(codes, dict) or not codes or not isinstance(subnet_codes, dict) or not subnet_codes:
        raise ValueError("Regional naming shortcodes must be configured")
    from deployment_contract import environment_registry
    registry = environment_registry()
    documents = {
        scope: load_config(root / entry["configuration_scope"])
        for scope, entry in registry["scopes"].items() if entry["enabled"]
    }
    if selected in documents:
        documents[selected] = resolved
    validate_vnet_overlap(documents)
    for scope, document in documents.items():
        if selected and scope != selected:
            continue
        validate_pim_configuration(document)
        validate_avd(document["avd"], identity)
        config = document["w365"]
        for policies in (config.get("provisioning_policies") or {}).values():
            for policy in (policies or {}).values():
                validate_join(policy, identity, active=policy["enabled"], w365=True)
        validate_enterprise_ai(
            document["platform_ops"],
            document["network"],
            document["global"]["location"],
            subnet_codes,
        )
        validate_managed_gallery(document)
        gallery = document["compute_gallery"]
        if gallery.get("replication_storage_sku") not in {None, "Standard_LRS", "Standard_ZRS", "Premium_LRS"}:
            raise ValueError("Unsupported Gallery replication storage SKU")
    print(f"Audited {len(files)} environment YAML files in the tenant, test, and prod trees")


if __name__ == "__main__":
    try:
        main(json.load(sys.stdin) if sys.argv[1:] == ["--resolved-stdin"] else None)
    except (KeyError, ValueError, TypeError) as exc:
        sys.exit(f"Environment template validation failed: {exc}")
