"""Check Cloud PC assignments before any policy can be deployed."""

import argparse
from datetime import datetime, timedelta, timezone
from itertools import combinations
import json
import re
import subprocess
from urllib.parse import urlsplit

from scope_values import ROOT, load_scope


KINDS = ("provisioning_policies", "user_settings_policies")
PERSONAS = {"standard", "privileged"}
HARDENING = ("trusted_launch_enabled", "encryption_at_host_enabled", "credential_guard_enabled")
REFERENCES = ("security_baseline_ref", "defender_onboarding_ref", "asr_profile_ref", "host_security_profile_ref",
              "session_profile_ref", "diagnostics_profile_ref")


def uuid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value, re.I):
        raise ValueError("Expected an Entra or Graph object UUID")
    return value.lower()


def groups(policy, name):
    values = policy.get(name, [])
    if not isinstance(values, list):
        raise ValueError(f"{name} must be an array")
    ids = {uuid(value) for value in values}
    if len(ids) != len(values):
        raise ValueError(f"Duplicate ID in {name}")
    return ids


def validate_host(host):
    if type(host["enabled"]) is not bool or not all(host[flag] is True for flag in HARDENING):
        raise ValueError("Host configuration requires Trusted Launch, encryption and Credential Guard")
    if host["bitlocker_cipher"] != "XTS-AES-256" or host["autopatch"]["ring"] not in {"fast", "broad"}:
        raise ValueError("Invalid BitLocker cipher or Autopatch ring")
    for key in (*REFERENCES, "timezone", "language_pack", "os_baseline_version"):
        if not isinstance(host[key], str) or not host[key].strip():
            raise ValueError(f"Host configuration requires {key}")
    if not re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", host["language_pack"]):
        raise ValueError("Invalid Windows locale")
    for key, limit in (("max_image_age_days", 365), ("idle_session_timeout_minutes", 1440)):
        if type(host[key]) is not int or not 1 <= host[key] <= limit:
            raise ValueError(f"Invalid host threshold {key}")
    if any(host["rdp_device_redirection"][name] is not False for name in ("clipboard", "drive", "usb")):
        raise ValueError("Cloud PC baseline requires restricted device redirection")
    if host["enabled"] and not re.fullmatch(
        r"/subscriptions/[0-9a-f-]+/resourceGroups/[\w.-]+/providers/Microsoft.OperationalInsights/workspaces/[\w-]+",
        host["log_analytics_workspace_id"], re.I,
    ):
        raise ValueError("Host diagnostics requires a real Log Analytics workspace ID")


def all_policies(config):
    for kind in KINDS:
        regions = config.get(kind)
        if kind == "provisioning_policies" and kind not in config:
            regions = {key: value for key, value in config.items()
                       if key not in {"policy_steering", "host_configuration", "user_settings_policies"}}
        for region, policies in (regions or {}).items():
            for name, policy in (policies or {}).items():
                yield kind, region, name, policy


def validate(config, tenant_host):
    enabled = config.get("policy_steering", {}).get("enabled", False)
    host = config.get("host_configuration")
    if host is not None:
        validate_host(host)
    if type(enabled) is not bool or enabled and not (host and host["enabled"] and tenant_host.get("enabled")):
        raise ValueError("Steering requires enabled workload and tenant host configurations")
    if enabled:
        profiles = tenant_host["profiles"]
        for ref in [host[field] for field in REFERENCES] + [host["autopatch"]["profile_ref"]]:
            if not profiles[ref]["enabled"]:
                raise ValueError(f"Host profile {ref} is inactive")
        for field in (*REFERENCES, *HARDENING, "bitlocker_cipher", "timezone", "rdp_device_redirection",
                      "idle_session_timeout_minutes", "os_baseline_version", "log_analytics_workspace_id"):
            if host[field] != tenant_host[field]:
                raise ValueError(f"Workload host baseline disagrees with the tenant contract on {field}")
    for kind, region, name, policy in all_policies(config):
        if "persona" not in policy and kind == "provisioning_policies" and not enabled:
            continue  # Legacy provisioning schema.
        persona = policy["persona"]
        if persona not in PERSONAS or type(policy["enabled"]) is not bool:
            raise ValueError(f"Invalid persona or enabled flag for {region}.{name}")
        if type(policy["local_admin_enabled"]) is not bool or (persona == "standard" and policy["local_admin_enabled"]):
            raise ValueError("Standard users cannot have local administrator rights")
        targets = groups(policy, "assignment_group_ids")
        if targets & groups(policy, "exclusion_group_ids"):
            raise ValueError("A group cannot be included and excluded")
        if kind == "user_settings_policies":
            if (type(policy["restore_point_frequency_hours"]) is not int
                    or policy["restore_point_frequency_hours"] not in {4, 6, 12, 16, 24}
                    or type(policy["self_service_enabled"]) is not bool):
                raise ValueError("Invalid restore interval or self-service setting")
        elif policy["sso_enabled"] is not True or type(policy["autopatch_enabled"]) is not bool:
            raise ValueError("Steered provisioning requires SSO and an explicit Autopatch setting")
        if not policy["enabled"]:
            continue
        if not enabled or not targets:
            raise ValueError("Active persona policies require steering and at least one assignment group")
        if kind == "provisioning_policies":
            uuid(policy["license_group_id"])
            if policy["autopatch_enabled"]:
                uuid(policy["autopatch_group_id"])
            if not policy["image_id"] or policy["image_id"].startswith("__"):
                raise ValueError("Active provisioning requires a Cloud PC image")
            if persona == "privileged" and (not policy.get("compute_tier") or policy["compute_tier"].startswith("__")):
                raise ValueError("Privileged Cloud PCs require a concrete license/compute tier")
            published = datetime.fromisoformat(policy["image_published_at"].replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            if published.tzinfo is None or not now - timedelta(days=host["max_image_age_days"]) <= published <= now:
                raise ValueError("Cloud PC image publication evidence is stale or invalid")


def check_assignments(policies, resolve):
    """Resolve groups to ID sets, or pass identity sets for the offline check."""
    entries = []
    for scope, kind, region, name, policy in policies:
        if not policy.get("enabled"):
            continue
        def members(field):
            return set().union(*(resolve(group) for group in groups(policy, field)))
        included = members("assignment_group_ids")
        if included & members("exclusion_group_ids"):
            raise ValueError(f"Excluded members are still targeted in {scope}/{region}/{name}")
        entries.append((scope, kind, region, name, policy.get("persona"), included))
    for left, right in combinations(entries, 2):
        if ((left[4] or right[4]) and left[-1] & right[-1]
                and (left[0] != right[0] or left[1] == right[1] or left[2] != right[2] or left[4] != right[4])):
            raise ValueError(f"Overlapping Cloud PC assignments: {left[0]}/{left[3]} and {right[0]}/{right[3]}")


def validate_tenant(host):
    validate_host(host)
    owned = set()
    names = set()
    for profile in host["profiles"].values():
        if type(profile["enabled"]) is not bool:
            raise ValueError("Intune profile enabled flag must be boolean")
        if "profile_name" in profile:
            name = profile["profile_name"]
            if not isinstance(name, str) or not name.strip() or "__" in name or name.casefold() in names:
                raise ValueError("Intune profile names must be unique concrete names")
            names.add(name.casefold())
            for key in ("baseline_version", "feature_update_target_version"):
                if not re.fullmatch(r"\d{2}H[12]", profile[key]):
                    raise ValueError(f"Invalid Intune Windows release in {key}")
            if (not all(type(profile[key]) is bool for key in ("tamper_protection_enabled", "credential_guard_enabled", "secure_boot_required"))
                    or profile["default_rule_action"] not in {"audit", "block", "warn"}
                    or type(profile["idle_session_timeout_minutes"]) is not int or not 1 <= profile["idle_session_timeout_minutes"] <= 1440
                    or profile["bitlocker_encryption_method"] not in {"XtsAes128", "XtsAes256"}):
                raise ValueError("Invalid Intune host configuration properties")
        if profile["enabled"]:
            raw_id = profile.get("existing_profile_id") or profile.get("profile_id")
            identifier = uuid(raw_id) if raw_id else None
            settings = profile.get("graph_settings", [])
            if identifier is None and (not profile.get("profile_name") or not settings or
                    not all(isinstance(s, dict) and s.get("settingInstance", {}).get("settingDefinitionId") for s in settings)):
                raise ValueError("New Intune profiles require approved Settings Catalog graph_settings")
            targets = groups(profile, "assignment_group_ids")
            if not host["enabled"] or identifier in owned or not targets or targets & groups(profile, "exclusion_group_ids"):
                raise ValueError("Intune profiles require an enabled baseline, one owner and distinct nonempty targets")
            if identifier:
                owned.add(identifier)


def get_members(group):
    url = f"https://graph.microsoft.com/v1.0/groups/{group}/transitiveMembers/microsoft.graph.user?$select=id&$count=true"
    ids = set()
    while url:
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != "graph.microsoft.com" or not target.path.startswith("/v1.0/groups/"):
            raise ValueError("Unexpected Microsoft Graph pagination URL")
        result = json.loads(subprocess.check_output([
            "az", "rest", "--method", "get", "--url", url, "--headers", "ConsistencyLevel=eventual"
        ], text=True))
        ids.update(uuid(member["id"]) for member in result["value"])
        url = result.get("@odata.nextLink")
    return ids


def main(live_scope, scope=None, values_file=None):
    from functools import lru_cache
    from deployment_contract import environment_registry

    tenant_config = load_scope(ROOT, "tenant", values_file if scope == "tenant" else None,
                               domain="endpoint", test_preparation=scope != "tenant")["stacks"]["tenant_intune_mgmt"]
    tenant = tenant_config.get("host_configuration", {})
    contract = tenant_config.get("policy_steering")
    if tenant:
        validate_tenant(tenant)
    print("tenant: Intune host configuration " + ("configured" if tenant.get("enabled", False) else "disabled"))
    policies = []
    selected = live_scope or scope
    enabled = tuple(name for name, entry in environment_registry()["scopes"].items() if entry["enabled"])
    for scope in (enabled if selected is None else (selected,) if selected != "tenant" else ()):
        config = load_scope(ROOT, scope, values_file, domain="w365")["w365"] or {}
        if contract and "policy_steering" in config:
            for region in contract["regions"]:
                for persona, names in contract["personas"].items():
                    for kind, name in zip(KINDS, (names["provisioning_policy"], names["user_settings_policy"]), strict=True):
                        if config[kind][region][name]["persona"] != persona:
                            raise ValueError(f"{scope}/{region}/{name} violates the tenant persona contract")
        validate(config, tenant)
        policies.extend((scope, *item) for item in all_policies(config))
        mode = "configured" if config.get("policy_steering", {}).get("enabled", False) else "disabled"
        host_mode = "configured" if config.get("host_configuration", {}).get("enabled", False) else "disabled"
        print(f"{scope}: Cloud PC policy steering {mode}, host configuration {host_mode}")
    steering_active = any(p.get("enabled") and p.get("persona") for scope, _, _, _, p in policies if scope == live_scope)
    resolve = lru_cache(maxsize=None)(get_members) if steering_active else lambda group: {group}
    check_assignments(policies, resolve)
    if steering_active:
        for scope, kind, _, name, policy in policies:
            if scope == live_scope and kind == "provisioning_policies" and policy.get("enabled") and policy.get("persona"):
                included = set().union(*(resolve(group) for group in groups(policy, "assignment_group_ids")))
                if not included or included - resolve(uuid(policy["license_group_id"])):
                    raise ValueError(f"Cloud PC targeting does not match license membership for {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-scope")
    parser.add_argument("--scope")
    parser.add_argument("--values-file")
    args = parser.parse_args()
    if args.values_file and not args.scope:
        parser.error("--values-file requires --scope")
    try:
        main(args.live_scope, args.scope, args.values_file)
    except (KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Cloud PC readiness blocked: {exc}\n")
