"""Validate the existing Terraform deployment bindings and toolchain."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from environment_config import load_config


TERRAFORM_VERSION = "1.9.5"
STACKS = (
    "identity", "security", "endpoint", "network",
    "platform", "services", "avd", "w365",
)


def routine_pim_enabled(scope, stack):
    root = Path(__file__).resolve().parents[1] / "scopes"
    if stack == "identity" and scope == "tenant":
        config = load_config(root / "global.yaml", root / "tenant")
        return config.get("stacks", {}).get("identity", {}).get("pim_for_groups", {}).get("enabled") is True
    if stack == "security" and scope == "tenant":
        config = load_config(root / "global.yaml", root / "tenant")
        return config.get("stacks", {}).get("security", {}).get("pim", {}).get("enabled") is True
    if stack == "platform":
        entry = environment_registry()["scopes"].get(scope)
        if entry and entry["enabled"]:
            config = load_config(root / "global.yaml", root / entry["configuration_scope"])
            return config.get("platform_ops", {}).get("governance", {}).get("pim", {}).get("enabled") is True
    return False


STATE_KEYS = {
    "identity": "00-tenant-identity-sec.tfstate",
    "security": "security.tfstate",
    "endpoint": "01-tenant-intune-mgmt.tfstate",
    "network": "network.tfstate",
    "platform": "platform-ops.tfstate",
    "services": "services.tfstate",
    "avd": "avd.tfstate",
    "w365": "w365.tfstate",
}
DOMAIN_STACKS = {
    "identity": "identity",
    "security": "security",
    "endpoint": "endpoint",
    "network": "network",
    "platform": "platform",
    "services": "services",
    "avd": "avd",
    "w365": "w365",
}

# These declarations are shipped independently or are required before the
# repository configuration can be loaded. Keep their syntax static, but
# synchronize and validate each endpoint against the central catalog.
STATIC_VERSIONS = (
    ("modules/services/virtual-machine/main.tf", r'(default\s*=\s*")([0-9-]+)(")', "arm_api", "virtual_machines", 1),
    ("modules/services/github-runners/functions.tf", r'(default\s*=\s*")([0-9-]+)(")', "arm_api", "storage_tables", 1),
    ("modules/services/github-runners/runtime/azure_runtime.py", r'("api-version":\s*")([0-9-]+)(")', "arm_api", "gallery_image_versions", 1),
    ("modules/services/github-runners/runtime/github_api.py", r'("X-GitHub-Api-Version":\s*")([0-9-]+)(")', None, "github_api", 2),
    ("modules/services/github-runners/runtime/bootstrap-vm.sh", r"(identity/oauth2/token\" --data-urlencode 'api-version=)([0-9-]+)(')", "instance_metadata_api", "identity", 1),
    ("modules/services/github-runners/runtime/bootstrap-vm.sh", r'(vmId\?api-version=)([0-9-]+)(&)', "instance_metadata_api", "compute", 1),
    ("modules/services/github-runners/runtime/bootstrap-vm.sh", r"(api-version=)([0-9-]+)(' --data-urlencode \"nonce=)", "instance_metadata_api", "attestation", 1),
    ("bootstrap/02-setup-github-oidc.sh", r'(graph\.microsoft\.com/)(beta|v1\.0)(/applications/)', "graph_api", "federated_credentials", 2),
    ("scripts/validate-intune-policy-conflicts.sh", r'(graph\.microsoft\.com/)(beta|v1\.0)(/deviceManagement)', "graph_api", "device_management", 1),
    ("scripts/validate-cloud-pc-steering.py", r'(graph\.microsoft\.com/)(beta|v1\.0)(/groups/)', "graph_api", "groups", 1),
    ("scripts/azure_storage_discovery.py", r'(query\["api-version"\] != ")([0-9-]+)(")', "arm_api", "storage_accounts", 2),
    ("scripts/azure_collection_helper.ps1", r"(\['api-version'\] -cne ')([0-9-]+)(')", "arm_api", "storage_accounts", 1),
    ("scripts/azure_blob_inventory.py", r'("x-ms-version":\s*")([0-9-]+)(")', None, "storage_data_api", 1),
    ("scripts/runner-destroy.py", r'(role_id\}\?api-version=)([0-9-]+)(")', "arm_api", "role_definitions", 1),
    ("scripts/runner-destroy.py", r'("X-GitHub-Api-Version":\s*")([0-9-]+)(")', None, "github_api", 1),
    ("scripts/runner-initialize.py", r'(dcr\}\?api-version=)([0-9-]+)(")', "arm_api", "data_collection_rules", 1),
    ("scripts/runner-initialize.py", r'(role_id\}\?api-version=)([0-9-]+)(")', "arm_api", "role_definitions", 1),
    ("scripts/runner-operational-readiness.py", r'(azure_get\(f"\{policy\}/ruleCollectionGroups/\{group\}", ")([0-9-]+)(")', "arm_api", "network", 1),
    ("scripts/runner-operational-readiness.py", r'(azure_get\((?:subnet_id|props\["routeTable"\]\["id"\]|profile\["firewall_id"\]), ")([0-9-]+)(")', "arm_api", "network", 3),
    ("scripts/runner-operational-readiness.py", r'(azure_get\(f"\{image\}/versions/\{version\}", ")([0-9-]+)(")', "arm_api", "gallery_image_versions", 1),
    ("scripts/runner-operational-readiness.py", r'(azure_get\(target, ")([0-9-]+)(")', "arm_api", "key_vault", 1),
    ("scripts/verify-live-readiness.sh", r'(check_version Terraform )([0-9.]+)( )', None, "terraform_cli", 1),
    ("scripts/verify-live-readiness.sh", r'(check_version "Azure CLI" )([0-9.]+)( )', "tooling", "azure_cli_minimum", 1),
    ("modules/avd/domain-avd-hostpool/main.tf", r'(galleryartifacts/Configuration_)([0-9.]+)(\.zip)', None, "avd_dsc_artifact_version", 1),
    ("modules/endpoint/intune-policies/variables.tf", r'(default\s*=\s*")(beta|v1\.0)(")', "graph_api", "device_management", 1),
    ("modules/services/github-runners/functions.tf", r'(runtime_version\s*=\s*")([0-9.]+)(")', None, "function_python_runtime", 1),
    ("modules/avd/domain-avd-hostpool/session-hosts.tf", r'(type\s*=\s*"AADLoginForWindows"\s*\n\s*type_handler_version\s*=\s*")([0-9.]+)(")', "avd_extension_versions", "entra_join", 1),
    ("modules/avd/domain-avd-hostpool/session-hosts.tf", r'(type\s*=\s*"JsonADDomainExtension"\s*\n\s*type_handler_version\s*=\s*")([0-9.]+)(")', "avd_extension_versions", "domain_join", 1),
    ("modules/avd/domain-avd-hostpool/session-hosts.tf", r'(type\s*=\s*"DSC"\s*\n\s*type_handler_version\s*=\s*")([0-9.]+)(")', "avd_extension_versions", "dsc", 1),
    (".gitlab-ci.yml", r'(releases[.]hashicorp[.]com/terraform/)([0-9.]+)(/terraform_)', None, "terraform_cli", 2),
)


def static_versions(root, technical, *, sync=False):
    for name, pattern, section, key, expected in STATIC_VERSIONS:
        path = root / name
        if not path.exists():
            continue  # Isolated fixtures may contain only part of the repository.
        value = technical[section][key] if section else technical[key]
        text = path.read_text(encoding="utf-8")
        matches = list(re.finditer(pattern, text))
        if len(matches) != expected:
            raise ValueError(f"{name}: expected {expected} version declarations for {key}")
        if sync:
            updated = re.sub(pattern, lambda match: match[1] + value + match[3], text)
            if updated != text:
                path.write_text(updated, encoding="utf-8", newline="")
        elif any(match[2] != value for match in matches):
            raise ValueError(f"{name}: {key} version differs from scopes/global.yaml")


def deployment_order(dependencies):
    return [domain for tier in deployment_tiers(dependencies) for domain in tier]


def deployment_tiers(dependencies):
    """Return deterministic topological rollout waves from the registry graph."""
    if not isinstance(dependencies, dict) or set(dependencies) != set(STACKS):
        raise ValueError("Invalid domain dependency graph")
    remaining = {}
    for domain, upstream in dependencies.items():
        if (not isinstance(upstream, list) or not all(isinstance(item, str) and item in dependencies for item in upstream)
                or len(set(upstream)) != len(upstream)):
            raise ValueError("Invalid domain dependency")
        remaining[domain] = set(upstream)
    tiers = []
    while remaining:
        ready = sorted(domain for domain, upstream in remaining.items() if not upstream)
        if not ready:
            raise ValueError("Cyclic domain dependencies")
        tiers.append(ready)
        for domain in ready:
            del remaining[domain]
        for upstream in remaining.values():
            upstream.difference_update(ready)
    return tiers


def environment_registry(path=None):
    from environment_config import EnvironmentLoader
    import yaml

    path = path or Path(__file__).resolve().parents[1] / "scopes" / "registry.yml"
    with path.open(encoding="ascii") as stream:
        registry = yaml.load(stream, Loader=EnvironmentLoader)
    required = {"schema_version", "tenant_backend", "domains", "dependencies", "bindings", "scopes", "permitted_empty_branches"}
    optional = {"deployment_profiles", "private_runner_domains", "default_deployment_profile", "tenant_deployment_profile"}
    if (not isinstance(registry, dict) or not required <= set(registry) <= required | optional
            or type(registry["schema_version"]) is not int or registry["schema_version"] != 1):
        raise ValueError("Invalid environment registry")
    scopes = registry["scopes"]
    if not isinstance(scopes, dict) or not scopes:
        raise ValueError("Environment registry is empty")
    fields = {"enabled", "security_profile", "allow_self_review", "state_writer_queue", "state_prefix", "values_scope", "configuration_scope", "identity_prefix",
              "github_plan_environment", "github_apply_environment", "github_rg_provisioner_environment"}
    prefixes, identity_prefixes, github_owners = set(), set(), {}
    for name, config in scopes.items():
        if (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", name) or name == "tenant"
                or not isinstance(config, dict) or not fields <= set(config) <= fields | {"deployment_profile"} or type(config["enabled"]) is not bool
                or type(config["allow_self_review"]) is not bool
                or config["state_writer_queue"] not in {"single", "max"}
                or config["security_profile"] not in {"production", "nonproduction"}
                or (config["security_profile"] == "production" and config["allow_self_review"])
                or not isinstance(config["state_prefix"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9/-]{0,99}", config["state_prefix"])
                or "//" in config["state_prefix"] or config["state_prefix"].endswith("/")
                or any(not isinstance(config[key], str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", config[key]) for key in fields - {"enabled", "security_profile", "allow_self_review", "state_writer_queue", "state_prefix"})):
            raise ValueError("Invalid environment registry entry")
        if config["state_prefix"] in prefixes:
            raise ValueError("State prefixes must be unique")
        prefixes.add(config["state_prefix"])
        if config["identity_prefix"] in identity_prefixes:
            raise ValueError("Identity prefixes must be unique")
        identity_prefixes.add(config["identity_prefix"])
        for key in ("github_plan_environment", "github_apply_environment", "github_rg_provisioner_environment"):
            if github_owners.setdefault(config[key], name) != name:
                raise ValueError("GitHub scopes cannot be shared across workload scopes")
        if config["security_profile"] == "production" and config["github_plan_environment"] == config["github_apply_environment"]:
            raise ValueError("Production plan and apply scopes must be distinct")
    if registry["tenant_backend"] not in scopes or not scopes[registry["tenant_backend"]]["enabled"]:
        raise ValueError("Invalid tenant backend environment")
    # Existing backend keys are immutable; changing these mappings requires a migration.
    if (registry["tenant_backend"] != "prod" or
            any(name not in scopes or scopes[name]["state_prefix"] != prefix
                for name, prefix in (("test", "greenfield/test"), ("prod", "greenfield")))):
        raise ValueError("Existing State bindings cannot be changed")
    if scopes["prod"]["security_profile"] != "production":
        raise ValueError("Existing production security profile cannot be downgraded")
    if registry["domains"] != list(STACKS):
        raise ValueError("Registry domains do not match the canonical roots")
    deployment_order(registry["dependencies"])
    private_domains = registry.get("private_runner_domains", ["avd", "w365"])
    if (not isinstance(private_domains, list) or not all(isinstance(item, str) for item in private_domains)
            or len(private_domains) != len(set(private_domains))
            or not {"avd", "w365"} <= set(private_domains) <= set(STACKS[3:])):
        raise ValueError("Invalid private runner domains")
    profiles = registry.get("deployment_profiles", {})
    if not isinstance(profiles, dict) or set(profiles) not in (set(), {"free", "standard", "enterprise"}):
        raise ValueError("Invalid deployment profiles")
    for domains in profiles.values():
        if (not isinstance(domains, list) or not domains or
                any(not isinstance(domain, str) or domain not in registry["domains"] for domain in domains)
                or len(domains) != len(set(domains))):
            raise ValueError("Invalid deployment profile domains")
        if any(set(registry["dependencies"][domain]) - set(domains) for domain in domains):
            raise ValueError("Deployment profile omits a registered prerequisite")
    valid_profiles = {"configured", *profiles}
    defaults = [registry.get("default_deployment_profile", "configured")]
    defaults.append(registry.get("tenant_deployment_profile", defaults[0]))
    defaults.extend(entry.get("deployment_profile", defaults[0]) for entry in scopes.values())
    if not all(isinstance(name, str) and name in valid_profiles for name in defaults):
        raise ValueError("Invalid default deployment profile")
    expected_bindings = {
        "tenant": {name: STATE_KEYS[name] for name in STACKS[:3]},
        **{
            name: {
                domain: f"{entry['state_prefix']}/{STATE_KEYS[domain]}"
                for domain in STACKS[3:]
            }
            for name, entry in scopes.items() if entry["enabled"]
        },
    }
    if registry["bindings"] != expected_bindings:
        raise ValueError("Registry contains invalid baseline bindings")
    branches = registry["permitted_empty_branches"]
    if not isinstance(branches, dict) or set(branches) != set(registry["bindings"]):
        raise ValueError("Invalid permitted empty branches")
    for scope, domains in branches.items():
        if not isinstance(domains, dict) or set(domains) - set(registry["bindings"][scope]):
            raise ValueError("Invalid permitted empty branch domain")
        for paths in domains.values():
            if (not isinstance(paths, list) or not all(isinstance(p, str) and
                    re.fullmatch(r"[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)*", p) for p in paths)
                    or len(paths) != len(set(paths))):
                raise ValueError("Invalid permitted empty branch path")
    return registry


def deployment_selection(registry, scope, profile="auto", stack="all"):
    """Resolve manual selection only; never change enabled flags or security."""
    bindings = registry["bindings"]
    if scope != "all" and scope not in bindings:
        raise ValueError("Unknown or disabled environment")
    profiles = {"configured": registry["domains"], **registry.get("deployment_profiles", {})}
    if profile != "auto" and profile not in profiles:
        raise ValueError("Unknown deployment profile")
    if stack != "all" and stack not in registry["domains"]:
        raise ValueError("Unknown deployment domain")
    default = registry.get("default_deployment_profile", "configured")
    selection = {}
    for name, domains in bindings.items():
        if scope not in ("all", name):
            continue
        effective = profile
        if effective == "auto":
            effective = (registry.get("tenant_deployment_profile", default) if name == "tenant"
                         else registry["scopes"][name].get("deployment_profile", default))
        allowed = [domain for domain in domains
                   if domain in profiles[effective] and stack in ("all", domain)]
        if allowed:
            selection[name] = {"profile": effective, "domains": allowed}
    if not selection:
        raise ValueError("No registered domain matches the selected scope and profile")
    return selection


def binding(scope, stack):
    registry = environment_registry()
    if scope != "tenant" and not registry["scopes"].get(scope, {}).get("enabled"):
        raise ValueError("Unsupported scope and stack binding")
    key = registry["bindings"].get(scope, {}).get(stack)
    if key is not None:
        return registry["tenant_backend"] if scope == "tenant" else scope, key
    raise ValueError("Unsupported scope and stack binding")


def workflow_environment(scope, role):
    if role not in {"plan", "apply"}:
        raise ValueError("Unsupported workflow role")
    if scope == "tenant":
        return "tenant"
    entry = environment_registry()["scopes"].get(scope)
    if not entry or not entry["enabled"]:
        raise ValueError("Unknown or disabled environment")
    return entry[f"github_{role}_environment"]


def operator_role_name(scope):
    entry = environment_registry()["scopes"].get(scope)
    if not entry or not entry["enabled"]:
        raise ValueError("Unknown or disabled workload scope")
    template = Path(__file__).resolve().parents[1] / "bootstrap" / "azure-custom-role.json"
    return f"{json.loads(template.read_text(encoding='ascii'))['Name']} ({scope})"


def rg_provisioner_environment(scope):
    entry = environment_registry()["scopes"].get(scope)
    if not entry or not entry["enabled"]:
        raise ValueError("Unknown or disabled environment")
    return entry["github_rg_provisioner_environment"]


def stack_for_domain(domain):
    try:
        return DOMAIN_STACKS[domain]
    except KeyError:
        raise ValueError("Unknown workload domain") from None


def runner_config_paths(scope, *, root=None):
    """Discover runner files by their region and instance directory names."""
    entry = environment_registry()["scopes"].get(scope)
    if not entry or not entry["enabled"]:
        raise ValueError("Unknown or disabled environment")
    base = Path(root) if root is not None else Path.cwd()
    directory = base / "scopes" / entry["configuration_scope"] / "services" / "runners"
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Missing runner configuration directory")
    paths = sorted(directory.rglob("*"))
    if any(path.is_symlink() for path in paths):
        raise ValueError("Runner configuration cannot contain symbolic links")
    candidates = {}
    for path in paths:
        if not path.is_file() or path.name != "runner.yaml":
            continue
        parts = path.relative_to(directory).parts
        if len(parts) != 3 or not all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", part) for part in parts[:2]):
            raise ValueError("Invalid runner configuration path")
        candidates[f"{parts[0]}/{parts[1]}"] = path
    return candidates


def runner_config_path(scope, *, root=None, instance=None):
    """Select a runner explicitly when more than one exists."""
    candidates = runner_config_paths(scope, root=root)
    if instance is not None:
        if instance not in candidates:
            raise ValueError("Unknown runner instance")
        return candidates[instance]
    if len(candidates) != 1:
        raise ValueError("Select a runner instance")
    return next(iter(candidates.values()))


def storage_scope(scope):
    if scope == "tenant":
        return environment_registry()["tenant_backend"]
    entry = environment_registry()["scopes"].get(scope)
    if entry and entry["enabled"]:
        return scope
    raise ValueError("Unknown or disabled environment")


def check_terraform(executable):
    import yaml

    with (Path(__file__).resolve().parents[1] / "scopes/global.yaml").open(encoding="utf-8") as stream:
        version = yaml.safe_load(stream)["tenant"]["technical"]["terraform_cli"]
    if version != TERRAFORM_VERSION:
        raise ValueError("Terraform CLI version requires saved-plan compatibility review")
    details = json.loads(subprocess.check_output([executable, "version", "-json"]))
    if details["terraform_version"] != version:
        raise ValueError(f"Terraform {version} is required")
    return details


def check_versions(root):
    """Check static declarations that Terraform and CI cannot read from YAML."""
    import hcl2
    import yaml

    with (root / "scopes/global.yaml").open(encoding="utf-8") as stream:
        technical = yaml.safe_load(stream)["tenant"]["technical"]
    if technical["terraform_cli"] != TERRAFORM_VERSION:
        raise ValueError("Terraform CLI version differs from scopes/global.yaml")
    static_versions(root, technical)
    for folder in ("stacks", "modules"):
        for path in (root / folder).rglob("*.tf"):
            if ".terraform" in path.parts:
                continue
            with path.open(encoding="utf-8") as stream:
                document = hcl2.load(stream)
            for block in document.get("terraform", []):
                minimum = block.get("required_version")
                if minimum and minimum not in technical["terraform_constraints"]:
                    raise ValueError(f"{path}: Terraform constraint differs from scopes/global.yaml")
                for providers in block.get("required_providers", []):
                    for provider in providers.values():
                        if "version" in provider and provider["version"] != technical["provider_constraints"].get(provider.get("source")):
                            raise ValueError(f"{path}: provider constraint differs from scopes/global.yaml")
    for path in (root / "stacks").glob("*/.terraform.lock.hcl"):
        with path.open(encoding="utf-8") as stream:
            blocks = hcl2.load(stream)["provider"]
        for block in blocks:
            for name, provider in block.items():
                if provider["version"] != technical["provider_locks"].get(name.removeprefix("registry.terraform.io/")):
                    raise ValueError(f"{path}: locked provider differs from scopes/global.yaml")
    for file, key in (("scripts/ci-requirements.txt", "ci_dependencies"),
                      ("modules/services/github-runners/runtime/requirements.txt", "runner_dependencies")):
        lines = (root / file).read_text(encoding="utf-8").splitlines()
        if set(lines) != {f"{name}{spec}" for name, spec in technical[key].items()}:
            raise ValueError(f"{file}: dependencies differ from scopes/global.yaml")
    for path in list((root / ".github/workflows").glob("*.yml")) + list((root / ".github/actions").glob("*/action.yml")):
        text = path.read_text(encoding="utf-8")
        for version in re.findall(r'(?m)^\s*(?:TF_VERSION|terraform_version):\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)', text):
            if version != technical["terraform_cli"]:
                raise ValueError(f"{path}: Terraform CLI version differs from scopes/global.yaml")
        for version in re.findall(r'(?m)^\s*python-version:\s*["\']?([0-9]+\.[0-9]+)', text):
            if version != technical["tooling"]["python"]:
                raise ValueError(f"{path}: Python version differs from scopes/global.yaml")
        for action, reference in re.findall(
            r'(?m)^\s*uses:\s+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@([^\s#]+)', text
        ):
            expected = technical["github_actions"].get(action)
            if expected is None:
                raise ValueError(f"{path}: {action} is missing from the central GitHub Action policy")
            if reference != expected["sha"] or not re.fullmatch(r"[0-9a-f]{40}", reference):
                raise ValueError(f"{path}: {action} is not pinned to the reviewed immutable SHA")


def sync_versions(root):
    """Update literal declarations while leaving provider lockfiles intact."""
    import yaml

    with (root / "scopes/global.yaml").open(encoding="utf-8") as stream:
        technical = yaml.safe_load(stream)["tenant"]["technical"]
    # Saved-plan decoding is tied to this version and must be reviewed before
    # synchronizing a different CLI version into deployment workflows.
    if technical["terraform_cli"] != TERRAFORM_VERSION:
        raise ValueError("Terraform CLI version requires saved-plan compatibility review")

    static_versions(root, technical, sync=True)

    def update(path, transform):
        before = path.read_text(encoding="utf-8")
        after = transform(before)
        if after != before:
            path.write_text(after, encoding="utf-8", newline="")

    provider_pattern = re.compile(r'(source\s*=\s*"([^"\n]+)"\s*\n\s*version\s*=\s*")([^"\n]+)(")')
    for folder in ("stacks", "modules"):
        for path in (root / folder).rglob("*.tf"):
            if ".terraform" in path.parts:
                continue
            update(path, lambda text: provider_pattern.sub(
                lambda match: match[1] + technical["provider_constraints"].get(match[2], match[3]) + match[4], text))
    version_pattern = re.compile(r'(?m)^(\s*(?:TF_VERSION|terraform_version):\s*["\']?)([0-9]+\.[0-9]+\.[0-9]+)')
    python_pattern = re.compile(r'(?m)^(\s*python-version:\s*["\']?)([0-9]+\.[0-9]+)')
    action_pattern = re.compile(
        r'(?m)^(\s*uses:\s+)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@([^\s#]+)(?:\s+#.*)?$'
    )
    for path in list((root / ".github/workflows").glob("*.yml")) + list((root / ".github/actions").glob("*/action.yml")):
        def workflow_versions(text):
            text = version_pattern.sub(lambda match: match[1] + technical["terraform_cli"], text)
            text = python_pattern.sub(lambda match: match[1] + technical["tooling"]["python"], text)
            return action_pattern.sub(
                lambda match: match[1] + match[2] + "@" + technical["github_actions"].get(
                    match[2], {"sha": match[3]}
                )["sha"] + f' # v{technical["github_actions"][match[2]]["version"]}'
                if match[2] in technical["github_actions"] else match[0],
                text,
            )
        update(path, workflow_versions)
    for file, key in (("scripts/ci-requirements.txt", "ci_dependencies"),
                      ("modules/services/github-runners/runtime/requirements.txt", "runner_dependencies")):
        update(root / file, lambda text: "".join(f"{name}{spec}\n" for name, spec in technical[key].items()))
    check_versions(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("registry")
    commands.add_parser("deployment-tiers")
    selection = commands.add_parser("deployment-selection")
    selection.add_argument("scope")
    selection.add_argument("profile", nargs="?", default="auto")
    selection.add_argument("stack", nargs="?", default="all")
    commands.add_parser("check-versions")
    commands.add_parser("sync-versions")
    lookup = commands.add_parser("binding")
    lookup.add_argument("scope")
    lookup.add_argument("stack")
    commands.add_parser("scopes")
    environment = commands.add_parser("environment")
    environment.add_argument("scope")
    workflow = commands.add_parser("workflow-environment")
    workflow.add_argument("scope")
    workflow.add_argument("role", choices=("plan", "apply"))
    rg_environment = commands.add_parser("rg-provisioner-environment")
    rg_environment.add_argument("scope")
    operator = commands.add_parser("operator-role-name")
    operator.add_argument("scope")
    domain_stack = commands.add_parser("stack-for-domain")
    domain_stack.add_argument("domain", choices=DOMAIN_STACKS)
    backend_scope = commands.add_parser("storage-scope")
    backend_scope.add_argument("scope")
    runner_config = commands.add_parser("runner-config")
    runner_config.add_argument("scope")
    runner_config.add_argument("instance", nargs="?")
    pim_enabled = commands.add_parser("routine-pim-enabled")
    pim_enabled.add_argument("scope")
    pim_enabled.add_argument("stack", choices=STACKS)
    execute = commands.add_parser("terraform")
    execute.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.command == "check-versions":
            check_versions(Path(__file__).resolve().parents[1])
            return 0
        if args.command == "sync-versions":
            sync_versions(Path(__file__).resolve().parents[1])
            return 0
        if args.command == "registry":
            print(json.dumps(environment_registry()))
            return 0
        if args.command == "deployment-tiers":
            print(json.dumps(deployment_tiers(environment_registry()["dependencies"])))
            return 0
        if args.command == "deployment-selection":
            print(json.dumps(deployment_selection(environment_registry(), args.scope, args.profile, args.stack)))
            return 0
        if args.command == "scopes":
            print(json.dumps([name for name, config in environment_registry()["scopes"].items() if config["enabled"]]))
            return 0
        if args.command == "environment":
            config = environment_registry()["scopes"].get(args.scope)
            if not config or not config["enabled"]:
                raise ValueError("Unknown or disabled environment")
            print(json.dumps(config))
            return 0
        if args.command == "workflow-environment":
            print(workflow_environment(args.scope, args.role))
            return 0
        if args.command == "rg-provisioner-environment":
            print(rg_provisioner_environment(args.scope))
            return 0
        if args.command == "operator-role-name":
            print(operator_role_name(args.scope))
            return 0
        if args.command == "stack-for-domain":
            print(stack_for_domain(args.domain))
            return 0
        if args.command == "storage-scope":
            print(storage_scope(args.scope))
            return 0
        if args.command == "runner-config":
            print(runner_config_path(args.scope, instance=args.instance).relative_to(Path.cwd()).as_posix())
            return 0
        if args.command == "routine-pim-enabled":
            print(str(routine_pim_enabled(args.scope, args.stack)).lower())
            return 0
        if args.command == "binding":
            resolved_scope, key = binding(args.scope, args.stack)
            print(json.dumps({"storage_scope": resolved_scope, "key": key}))
            return 0
        arguments = args.args[1:] if args.args[:1] == ["--"] else args.args
        if not arguments:
            parser.error("Terraform arguments are required")
        positional = arguments[1:] if arguments[0].startswith("-chdir=") else arguments
        operation, *options = positional or [""]
        safe_init = (operation == "init" and options.count("-backend=false") == 1
                     and set(options) <= {"-backend=false", "-input=false", "-lockfile=readonly"})
        if not safe_init and positional != ["test"] and operation not in {"validate", "version", "fmt"}:
            raise ValueError("Only offline Terraform wrapper operations are supported")
        check_terraform("terraform")
        return subprocess.call(["terraform", *arguments])
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
