"""Check placeholder syntax, AVD template fields and the hybrid identity contract."""

from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import yaml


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


def validate_enterprise_ai(platform, network, region):
    ai = platform["ai"]
    for name in ("enabled", "search_enabled", "public_network_access_enabled", "local_auth_enabled"):
        if type(ai[name]) is not bool:
            raise ValueError(f"ai.{name} must be a boolean")
    if ai["public_network_access_enabled"] or ai["local_auth_enabled"]:
        raise ValueError("Enterprise AI requires private access and Microsoft Entra authentication")
    spoke, subnet = ai["private_endpoint_subnet_ref"].split(".")
    managed = network["spokes"][region][spoke]
    if subnet not in managed["subnets"]:
        raise ValueError("AI endpoint subnet must exist in the configured spoke")
    external = network.get("external_runner_spokes", {}).get(f"spokes.{region}.{spoke}", {})
    if ai["enabled"] and (not platform["enabled"] or not (
            managed["enabled"] or subnet in external.get("subnets", []))):
        raise ValueError("Active AI requires active Platform Ops and an available Network state subnet")
    if ai["openai_sku_name"] != "S0" or ai["search_sku"] not in {"basic", "standard", "standard2"}:
        raise ValueError("Select a supported OpenAI tier and a Search tier with Private Link")
    role = ai["rbac_assignments"]
    if role["role"] != "Cognitive Services OpenAI User" or not isinstance(role["principal_ids"], list):
        raise ValueError("Use the Cognitive Services OpenAI User role with a principal ID list")
    if ai["enabled"] and not all(re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", x)
                                 for x in role["principal_ids"]):
        raise ValueError("Active AI requires valid Entra object IDs")
    for model, settings in ai["deployments"].items():
        if (type(settings["enabled"]) is not bool or type(settings["capacity"]) is not int
                or settings["capacity"] <= 0 or settings["sku_name"] not in
                {"Standard", "GlobalStandard", "DataZoneStandard", "ProvisionedManaged"}
                or not all(isinstance(settings[key], str) and settings[key].strip()
                           for key in ("model_version", "rai_policy_name"))):
            raise ValueError(f"Invalid deployment settings for {model}")


def main():
    root = Path("environments")
    files = sorted(root.rglob("*.yaml"), key=lambda p: (p.name[:2], str(p)))
    parsed = {}
    for path in files:
        try:
            parsed[path] = yaml.safe_load(path.read_text(encoding="utf-8"))
            audit_placeholders(parsed[path])
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    tenant = parsed[root / "tenant/01-identity-security.yaml"]["stacks"]["tenant_identity_sec"]
    identity = tenant.get("identity", {}).get("hybrid_identity", {})
    if identity:
        validate_identity(identity)
    naming = parsed[root / "tenant/00-tenant-global.yaml"]["tenant"]["naming_standards"]
    codes = naming["region_short_codes"]
    if not {"westeurope", "northeurope", "germanywestcentral"} <= codes.keys():
        raise ValueError("Missing required regional naming shortcodes")
    if naming.get("subnet_region_short_codes") != {"westeurope": "we", "northeurope": "ne", "germanywestcentral": "gwc"}:
        raise ValueError("CAF subnet shortcodes must be we, ne and gwc")
    for scope in ("test", "prod"):
        directory = root / scope
        validate_avd(parsed[directory / "04-avd.yaml"]["avd"] or {}, identity)
        config = parsed[directory / "05-w365.yaml"]["w365"] or {}
        for policies in (config.get("provisioning_policies") or {}).values():
            for policy in (policies or {}).values():
                validate_join(policy, identity, active=policy["enabled"], w365=True)
        validate_enterprise_ai(
            parsed[directory / "02-platform-ops.yaml"]["platform_ops"],
            parsed[directory / "01-network.yaml"]["network"],
            parsed[directory / "00-global.yaml"]["global"]["location"],
        )
        gallery = parsed[directory / "03-shared-images.yaml"]["compute_gallery"]
        if gallery.get("replication_storage_sku", "Standard_LRS") not in {"Standard_LRS", "Standard_ZRS", "Premium_LRS"}:
            raise ValueError("Unsupported Gallery replication storage SKU")
    print(f"Audited {len(files)} environment YAML files in 00â€“05 order")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError) as exc:
        sys.exit(f"Environment template validation failed: {exc}")
