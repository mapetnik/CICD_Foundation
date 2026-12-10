"""Check rollout configuration and optionally query Azure without changing resources."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import UUID

import yaml

from scope_values import load_scope, load_scope_domains, security_gate
from gallery_config import validate_managed_gallery
from network_security import validate_central_private_dns
from placeholder_inventory import list_placeholders


ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"__[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*__")
STAGES = {
    "00": ("identity", "security"),
    "01": ("endpoint",),
    "02": ("network",),
    "03": ("platform_ops", "compute_gallery", "compute_vms"),
    "04": ("avd",),
    "05": ("w365",),
}
PROVIDERS = {
    "02": {"Microsoft.Network", "Microsoft.Insights"},
    "03": {"Microsoft.Compute", "Microsoft.Network", "Microsoft.Storage", "Microsoft.Insights",
           "Microsoft.OperationalInsights", "Microsoft.KeyVault", "Microsoft.CognitiveServices"},
    "04": {"Microsoft.DesktopVirtualization", "Microsoft.Compute", "Microsoft.Network",
           "Microsoft.Storage", "Microsoft.Insights", "Microsoft.KeyVault"},
    "05": set(),
}
STAGE_ENABLED = {
    "02": lambda config: any(item.get("enabled") is True
        for section in ("hubs", "spokes", "security_groups")
        for region in (config.get("network", {}).get(section) or {}).values()
        for item in (region or {}).values()),
    "03": lambda config: (
        config.get("platform_ops", {}).get("enabled") is True
        or config.get("compute_gallery", {}).get("enabled") is True
        or any(vm.get("enabled") is True
               for group in (config.get("compute_vms") or {}).values()
               for vm in group.values())
    ),
    "04": lambda config: any(
        item.get("enabled") is True
        for section in ("hostpools", "appgroups", "workspaces")
        for region in (config.get("avd", {}).get(section) or {}).values()
        for item in (region or {}).values()
    ),
    "05": lambda config: any(
        item.get("enabled") is True
        for section in ("provisioning_policies", "user_settings_policies")
        for region in (config.get("w365", {}).get(section) or {}).values()
        for item in (region or {}).values()
    ),
}


class Report:
    def __init__(self):
        self.failed = 0

    def emit(self, status, message):
        self.failed += status == "FAIL"
        print(f"[{status}] {message}")


def placeholders(node, path, active=False):
    if isinstance(node, dict):
        if node.get("enabled") is False:
            return
        active = active or node.get("enabled") is True
        for key, value in node.items():
            if active and isinstance(key, str):
                yield from ((path, token) for token in TOKEN.findall(key))
            yield from placeholders(value, (*path, str(key)), active)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from placeholders(item, (*path, str(index)), active)
    elif active and isinstance(node, str):
        yield from ((path, token) for token in TOKEN.findall(node))


def provider_names(config, stages):
    active = {stage for stage in stages if STAGE_ENABLED[stage](config)}
    providers = set().union(*(PROVIDERS[stage] for stage in active))
    platform = config.get("platform_ops", {})
    if "03" in active:
        if platform.get("ai", {}).get("search_enabled"):
            providers.add("Microsoft.Search")
        governance = platform.get("governance", {})
        if governance.get("defender_for_cloud", {}).get("enabled"):
            providers.add("Microsoft.Security")
        if platform.get("operations", {}).get("sentinel", {}).get("enabled"):
            providers.add("Microsoft.SecurityInsights")
        if any(runner.get("enabled") for runner in platform.get("github_vmss_runners", {}).values()):
            providers.update(("Microsoft.Web", "Microsoft.ManagedIdentity"))
    if "05" in active and any(
        policy.get("enabled") and (policy.get("storage") or {}).get("enabled")
        for region in (config.get("w365", {}).get("provisioning_policies") or {}).values()
        for policy in (region or {}).values()
    ):
        providers.add("Microsoft.Storage")
    return providers


def azure_cli(executable, subscription):
    def query(*args):
        environment = dict(os.environ, AZURE_EXTENSION_USE_DYNAMIC_INSTALL="no")
        proc = subprocess.run(
            [executable, *args, "--subscription", subscription, "--only-show-errors", "--output", "json"],
            env=environment, capture_output=True, text=True, timeout=60, check=True,
        )
        return json.loads(proc.stdout)
    return query


def attempt(report, label, check):
    try:
        check()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
        detail = str(exc) if type(exc) is ValueError else "Unable to verify from the Azure CLI response"
        report.emit("FAIL", f"{label}: {detail}.")


def supports_vm(rows, sku, region, zone):
    for row in rows:
        if row["name"].casefold() != sku.casefold():
            continue
        caps = {x["name"]: str(x["value"]).lower() for x in row["capabilities"]}
        if region not in {location.casefold() for location in row["locations"]}:
            continue
        zones = {
            str(value) for info in row["locationInfo"] if info["location"].casefold() == region
            for value in info.get("zones") or []
        }
        restricted = any(
            entry["type"].lower() == "location" or
            (entry["type"].lower() == "zone" and zone is not None and (
                not (entry.get("restrictionInfo") or {}).get("zones") or
                zone in entry["restrictionInfo"]["zones"]
            ))
            for entry in row.get("restrictions") or []
        )
        if (not restricted and (zone is None or zone in zones)
                and "v2" in caps.get("HyperVGenerations", "").replace(" ", "").split(",")
                and caps.get("TrustedLaunchDisabled", "false") == "false"
                and caps.get("EncryptionAtHostSupported") == "true"):
            return True
    return False


def verify_vms(config, region, azure, report):
    candidates = set()
    for group in config.get("compute_vms", {}).values():
        for vm in group.values():
            if vm.get("enabled"):
                candidates.add((vm["hub_ref"].split(".")[0], vm["vm_size"], vm.get("zone")))
    if not candidates:
        report.emit("WARN", "No enabled VM workload requires a live SKU check.")
        return
    results = {}
    for location, sku, zone in sorted(candidates, key=lambda item: (*item[:2], item[2] or "")):
        label = f"VM {sku} in {location}" + (f" zone {zone}" if zone else "")

        def check():
            if not re.fullmatch(r"[a-z0-9]+", location) or not re.fullmatch(r"[A-Za-z0-9_-]+", sku):
                raise ValueError("Invalid VM region or SKU")
            key = (location, sku)
            if key not in results:
                results[key] = azure("vm", "list-skus", "--location", location,
                                     "--resource-type", "virtualMachines", "--size", sku, "--all")
            if not supports_vm(results[key], sku, location, zone):
                raise ValueError("SKU is restricted or lacks the requested zone, Trusted Launch, or Encryption at Host")
            report.emit("PASS", f"{label} supports Gen2, Trusted Launch, and Encryption at Host.")

        attempt(report, label, check)


def verify_openai(config, region, azure, report):
    ai = config.get("platform_ops", {}).get("ai", {})
    deployments = ai.get("deployments", {}) if ai.get("enabled") else {}
    deployments = {name: settings for name, settings in deployments.items() if settings.get("enabled")}
    if not deployments:
        report.emit("WARN", "OpenAI has no enabled model deployments.")
        return

    catalog = None

    def read_catalog():
        nonlocal catalog
        group, account = (os.environ.get(key, "") for key in ("AI_RESOURCE_GROUP", "AI_ACCOUNT"))
        if not all(re.fullmatch(r"[A-Za-z0-9_.-]+", value) for value in (group, account)):
            raise ValueError("Set AI_RESOURCE_GROUP and AI_ACCOUNT to an existing OpenAI account in the deployment region")
        arguments = ("--resource-group", group, "--name", account)
        details = azure("cognitiveservices", "account", "show", *arguments)
        if details["location"].lower() != region or details["kind"].lower() != "openai":
            raise ValueError("The catalog account must be an OpenAI account in the deployment region")
        result = azure("cognitiveservices", "account", "list-models", *arguments)
        if not isinstance(result, list):
            raise ValueError("Unexpected account model catalog")
        catalog = result

    attempt(report, "OpenAI catalog", read_catalog)
    usages = None

    def read_usage():
        nonlocal usages
        result = azure("cognitiveservices", "usage", "list", "--location", region)
        if not isinstance(result, list):
            raise ValueError("Unexpected regional quota response")
        usages = result

    attempt(report, "OpenAI regional quota", read_usage)
    for name, settings in sorted(deployments.items()):
        sku, version, capacity = (settings[key] for key in ("sku_name", "model_version", "capacity"))
        if catalog is not None:
            found = any(row.get("name") == name and str(row.get("version")) == str(version)
                        and any(item.get("name") == sku for item in row.get("skus") or [])
                        for row in catalog)
            report.emit("PASS" if found else "FAIL",
                        f"OpenAI catalog {name} {version} ({sku}): {'available' if found else 'unavailable'}.")
        if usages is not None:
            quota_key = f"OpenAI.{sku}.{name}".casefold()
            matches = [row for row in usages if row.get("name", {}).get("value", "").casefold() == quota_key]
            if len(matches) != 1 or not all(type(matches[0].get(key)) in (int, float) for key in ("limit", "currentValue")):
                report.emit("FAIL", f"OpenAI quota {name} ({sku}): regional limit and usage could not be verified.")
            else:
                remaining = matches[0]["limit"] - matches[0]["currentValue"]
                report.emit("PASS" if remaining >= capacity else "FAIL",
                            f"OpenAI quota {name} ({sku}): {remaining:g} capacity units free, {capacity} requested.")
    report.emit("WARN", "Azure SKU and quota results do not reserve deployment capacity.")


def verify_azure(config, stages, report):
    providers = provider_names(config, stages)
    if not providers and "03" not in stages:
        report.emit("WARN", "Selected stages have no subscription Azure CLI checks.")
        return
    subscription = str(UUID(config["global"]["subscription_id"]))
    if UUID(subscription).int == 0:
        raise ValueError("Configure a nonzero subscription UUID")
    executable = shutil.which("az")
    if not executable:
        raise ValueError("Install Azure CLI and sign in with read access to the configured subscription")
    azure = azure_cli(executable, subscription)
    for namespace in sorted(providers):
        def check():
            state = azure("provider", "show", "--namespace", namespace)["registrationState"]
            if state != "Registered":
                raise ValueError("Registration is incomplete")
            report.emit("PASS", f"Provider {namespace} is registered.")
        attempt(report, f"Provider {namespace}", check)
    if "03" in stages:
        region = config["global"]["location"]
        if not re.fullmatch(r"[a-z0-9]+", region):
            raise ValueError("Configure a valid Azure region")
        attempt(report, "VM availability", lambda: verify_vms(config, region, azure, report))
        attempt(report, "OpenAI readiness", lambda: verify_openai(config, region, azure, report))


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--stage", default="all", choices=(*STAGES, "all"))
    parser.add_argument("--live-azure", action="store_true")
    parser.add_argument("--values-file", type=Path)
    parser.add_argument("--require-values", action="store_true")
    parser.add_argument("--list-placeholders", action="store_true", help="List active and dormant placeholders without Azure checks.")
    args = parser.parse_args(argv)
    if args.list_placeholders:
        if args.live_azure:
            parser.error("--list-placeholders cannot be combined with --live-azure")
        try:
            list_placeholders(root, args.scope, args.stage)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            parser.exit(1, f"{exc}\n")
        return 0
    if args.scope == "all":
        parser.error("--scope all requires --list-placeholders")
    supported = ("00", "01") if args.scope == "tenant" else ("02", "03", "04", "05")
    if args.stage != "all" and args.stage not in supported:
        parser.error(f"{args.scope} supports stages {', '.join(supported)}")
    stages = supported if args.stage == "all" else (args.stage,)
    report = Report()
    try:
        if root == ROOT:
            security_gate(root)
        if args.scope == "tenant":
            for stage in stages:
                for domain_name in STAGES[stage]:
                    try:
                        config = load_scope(root, args.scope, args.values_file, args.require_values,
                                            domain=domain_name)
                        settings = config["stacks"][domain_name]
                        for path, token in placeholders(settings, (domain_name,)):
                            report.emit("FAIL", f"Stage {stage} {'.'.join(path)} contains {token}.")
                        report.emit("PASS", f"Stage {stage} {domain_name} active blocks have no unresolved placeholders.")
                    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as exc:
                        report.emit("FAIL", f"Stage {stage} {domain_name}: {exc}.")
            if args.live_azure:
                report.emit("WARN", "Tenant stages use Microsoft Graph; CLI validation requires an independently authorized OIDC session.")
            else:
                report.emit("WARN", "Azure checks were skipped. Use --live-azure for subscription checks.")
            status = "FAIL" if report.failed else "PASS"
            report.emit(status, f"Readiness checks completed with {report.failed} failure(s).")
            return int(report.failed > 0)
        config = load_scope_domains(root, args.scope, args.values_file, args.require_values)
        if config["global"]["environment"] != args.scope:
            raise ValueError("global.environment must match the selected scope")
        domain = config
        attempt(report, "Central Private DNS", lambda: validate_central_private_dns(config, stages))
        for stage in stages:
            stage_failures = report.failed
            roots = STAGES[stage]
            for key in roots:
                settings = domain[key]
                for path, token in placeholders(settings, (key,)):
                    report.emit("FAIL", f"Stage {stage} {'.'.join(path)} contains {token}.")
            if stage == "03":
                validate_managed_gallery(config)
                if config["compute_gallery"].get("enabled"):
                    for path, token in placeholders(config.get("image_definitions", {}), ("image_definitions",)):
                        report.emit("FAIL", f"Stage {stage} {'.'.join(path)} contains {token}.")
                # Runners have their own activation switch in Terraform.
                platform = domain["platform_ops"]
                if platform.get("enabled") is False:
                    for key, runner in platform.get("github_vmss_runners", {}).items():
                        for path, token in placeholders(runner, ("platform_ops", "github_vmss_runners", key)):
                            report.emit("FAIL", f"Stage {stage} {'.'.join(path)} contains {token}.")
                for path, token in placeholders(
                    config["global"].get("platform_management", {}), ("global", "platform_management"),
                ):
                    report.emit("FAIL", f"Stage {stage} {'.'.join(path)} contains {token}.")
            if report.failed == stage_failures:
                report.emit("PASS", f"Stage {stage} active blocks have no unresolved placeholders.")
        if args.live_azure:
            if args.scope != "tenant":
                attempt(report, "Azure readiness", lambda: verify_azure(config, stages, report))
            else:
                report.emit("WARN", "Tenant stages use Microsoft Graph and have no subscription Azure CLI checks.")
        else:
            report.emit("WARN", "Azure checks were skipped. Use --live-azure for subscription checks.")
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        report.emit("FAIL", f"Configuration: {exc}")
    status = "FAIL" if report.failed else "PASS"
    report.emit(status, f"Readiness checks completed with {report.failed} failure(s).")
    return int(report.failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
