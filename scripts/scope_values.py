"""Resolve operator-owned values after merging scope templates."""

import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess

import yaml

from environment_config import DuplicateYamlKey, EnvironmentLoader, merge, merge_document, record_sources


ROOT = Path(__file__).resolve().parents[1]
SCOPES = ("tenant", "test", "prod")
TOKEN = re.compile(r"__[A-Z0-9_]+__")
SHARED = {
    "__TENANT_ID__", "__COMPANY_CODE__", "__COUNTRY_CODE__",
    "__TFSTATE_STORAGE_ACCOUNT__", "__GITHUB_ORG__", "__GITHUB_REPO__",
}
GUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
SECRET_URI = r"https://[a-z0-9-]+[.]vault[.]azure[.]net/secrets/[A-Za-z0-9-]+(?:/[A-Za-z0-9]+)?"
TRACKED_ID = re.compile(
    rf"""(?im)(?:["']?\b(?:[a-z0-9_]+_)?(?:tenant|subscription)[_-]?id(?:__)?["']?\s*[:=]\s*(?:&\w+\s*)?["']?|/subscriptions/)({GUID})\b"""
)


def token_locations(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            child = (*path, str(key))
            yield from token_locations(key, child)
            yield from token_locations(value, child)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from token_locations(value, (*path, str(index)))
    elif isinstance(node, str):
        for token in TOKEN.findall(node):
            yield token, path


def inventory(node):
    return {token for token, _ in token_locations(node)}


def valid_value(token, value):
    if type(value) in (int, bool):
        return not token.endswith((
            "_ID__", "_URI__", "_KEY__", "_NAME__", "_CODE__", "_COST_CENTER__", "_EMAIL__",
            "_UPN__", "_USER__", "_SKU__", "_OFFER__", "_PUBLISHER__", "_ORG__", "_REPO__",
            "_FQDN__", "_RG__", "_USERNAME__", "_PATH__", "_ACCOUNT__",
        ))
    if not isinstance(value, str) or not value.isascii():
        return False
    if value == "":
        return True
    if value != value.strip() or TOKEN.search(value) or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return False
    if token.endswith("_SECRET_URI__"):
        return bool(re.fullmatch(SECRET_URI, value))
    if token.endswith("_SSH_PUBLIC_KEY__"):
        return bool(re.fullmatch(r"(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp[0-9]+) [A-Za-z0-9+/]+={0,2}(?: [ -~]+)?", value))
    if re.search(r"PASSWORD|SECRET|PRIVATE_KEY|CERTIFICATE", token) and not token.endswith("_VAULT_ID__"):
        return False
    if token.endswith(("_TENANT_ID__", "_SUBSCRIPTION_ID__", "_GROUP_ID__")):
        return bool(re.fullmatch(GUID, value))
    if token == "__COUNTRY_CODE__":
        return bool(re.fullmatch(r"[A-Z]{2}", value))
    if token == "__COMPANY_CODE__":
        return bool(re.fullmatch(r"[a-z0-9]+", value))
    if token.endswith("_STORAGE_ACCOUNT__"):
        return bool(re.fullmatch(r"[a-z0-9]{3,24}", value))
    if token.endswith(("_WORKSPACE_ID__", "_IMAGE_DEFINITION_ID__", "_MANAGED_IMAGE_ID__", "_PRIVATE_DNS_ZONE_ID__", "_VAULT_ID__")):
        return bool(re.fullmatch(rf"/subscriptions/{GUID}/resourceGroups/[\w.()-]+/providers/[\w.()-]+(?:/[\w.()-]+){{2,}}", value, re.I))
    if token.endswith(("_EMAIL__", "_UPN__", "_JOIN_USER__")):
        return bool(re.fullmatch(r"[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+[.][A-Za-z0-9-]+", value))
    if token.endswith("_OU_PATH__"):
        return bool(re.fullmatch(r"(?:OU|CN)=[\w .-]+(?:,(?:OU|CN|DC)=[\w .-]+)+", value, re.I))
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value))


def load_values(path, scope, expected, locations=None, sources=None, *, scope_wide=False):
    try:
        with path.open(encoding="ascii") as stream:
            document = yaml.load(stream, Loader=EnvironmentLoader)
    except (DuplicateYamlKey, yaml.MarkedYAMLError) as exc:
        mark = exc.mark if isinstance(exc, DuplicateYamlKey) else exc.problem_mark
        location = f":{mark.line + 1}:{mark.column + 1}" if mark else ""
        raise ValueError(f"{scope} {path}{location}: invalid YAML or duplicate key") from None
    except (OSError, ValueError, TypeError, yaml.YAMLError):
        raise ValueError(f"{scope} {path}: unreadable values file") from None
    if (not isinstance(document, dict) or document.keys() != {"schema_version", "scope", "values"}
            or type(document["schema_version"]) is not int or document["schema_version"] != 1
            or document["scope"] != scope or not isinstance(document["values"], dict)):
        raise ValueError(f"{scope} {path}: invalid schema_version, scope or values mapping")
    values = document["values"]
    extra = values.keys() - expected
    prefix = f"__{scope.upper().replace('-', '_')}_"
    if extra and (not scope_wide or any(
            not isinstance(key, str) or not TOKEN.fullmatch(key)
            or (key not in SHARED and not key.startswith(prefix)) for key in extra)):
        raise ValueError(f"{scope} {path}: unknown or cross-scope values key")
    missing = expected - values.keys()
    if missing:
        if locations is not None:
            key = sorted(missing)[0]
            yaml_path = locations[key]
            raise ValueError(f"{scope} {sources[yaml_path]} {'.'.join(yaml_path)}: missing {key} in values file {path}")
        raise ValueError(f"{scope} {path}: missing values keys: {', '.join(sorted(missing))}")
    for token, value in values.items():
        if not valid_value(token, value):
            raise ValueError(f"{scope} {path}: invalid identifier or scalar type at values.{token}")
    return values


def interpolate(document, values, scope, values_path, sources, *, test_preparation=False):
    def fail(path, problem):
        source = sources.get(path, "merged templates")
        raise ValueError(f"{scope} {source} {'.'.join(path)}: {problem} (values file {values_path})")

    def visit(node, path=(), active=False, disabled=False):
        if test_preparation and path == ("stacks", "security", "break_glass_accounts"):
            active = False
        if isinstance(node, dict):
            if len(path) == 3 and path[:2] == ("platform_ops", "github_vmss_runners"):
                active, disabled = False, False
            enabled = visit(node.get("enabled"), (*path, "enabled"), active, disabled)
            if "enabled" in node and type(enabled) is not bool:
                fail((*path, "enabled"), "expected a boolean")
            disabled = disabled or enabled is False
            active = active or enabled is True
            result = {}
            for key, value in node.items():
                child = (*path, str(key))
                resolved = visit(key, child, active, disabled)
                if not isinstance(resolved, type(key)) or resolved in result:
                    fail(child, "invalid or duplicate resolved mapping key")
                result[resolved] = enabled if key == "enabled" else visit(value, child, active, disabled)
            return result
        if isinstance(node, list):
            return [visit(item, (*path, str(index)), active, disabled) for index, item in enumerate(node)]
        if isinstance(node, str) and TOKEN.search(node):
            if TOKEN.fullmatch(node) and node in values and values[node] != "":
                return values[node]
            if active and not disabled:
                fail(path, "unresolved placeholder")
        return node

    return visit(document)


def resolve_greenfield_backend(scope, values, *, values_scope=None):
    """Fill an entirely unspecified backend deterministically from scope inputs."""
    if scope == "tenant":
        return values
    token_scope = (values_scope or scope).upper().replace("-", "_")
    tokens = [f"__{token_scope}_STATE_RG_NAME__", f"__{token_scope}_STATE_STORAGE_ACCOUNT__",
              f"__{token_scope}_STATE_CONTAINER_NAME__"]
    if any(token not in values for token in tokens):
        return values
    present = [bool(values[token]) for token in tokens]
    if all(present):
        return values
    if any(present):
        raise ValueError(f"{scope}: backend coordinates must be entirely supplied or entirely generated")
    company = values.get("__COMPANY_CODE__")
    subscription = values.get(f"__{token_scope}_SUBSCRIPTION_ID__")
    if not isinstance(company, str) or not re.fullmatch(r"[a-z0-9]+", company) or not isinstance(subscription, str) or not re.fullmatch(GUID, subscription):
        return values
    compact_scope = scope.replace("-", "")[:6]
    seed = subscription.lower() if scope == compact_scope else f"{subscription.lower()}:{scope}"
    suffix = sha256(seed.encode("ascii")).hexdigest()[:8]
    prefix = company[:8]
    result = dict(values)
    result[tokens[0]] = f"rg-{prefix}-tfstate-{scope}-{suffix}"
    result[tokens[1]] = f"st{prefix}{compact_scope}{suffix}"
    result[tokens[2]] = "tfstate"
    return result


def _domain_files(scope_path, domain, permitted=()):
    """Return only the declared domain fragments in their merge order."""
    if not isinstance(domain, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", domain):
        raise ValueError("Invalid target domain")
    directory = scope_path / domain
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError(f"{scope_path}: missing target domain directory {domain}")
    files = []
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"{scope_path}: symbolic links are not permitted in target domains")
        if path.is_file() and any(path.relative_to(directory).as_posix().startswith(name + "/") for name in permitted):
            raise ValueError(f"{path}: permitted empty branch contains files")
        if path.is_file() and path.suffix.lower() == ".yml":
            raise ValueError(f"{path}: use .yaml for target-domain fragments")
        if path.is_file() and path.suffix == ".yaml":
            files.append(path)
    if not files:
        raise ValueError(f"{directory}: target domain has no YAML fragments")
    for child in directory.rglob("*"):
        relative = child.relative_to(directory).as_posix()
        if any(relative == name or relative.startswith(name + "/") or name.startswith(relative + "/")
               for name in permitted):
            continue
        if child.is_dir() and not child.is_symlink() and not any(
                candidate.is_file() and candidate.suffix == ".yaml"
                for candidate in child.rglob("*")):
            raise ValueError(f"{child}: empty target-domain subdirectory")
    primary = directory / f"{domain}.yaml"
    ordered = [primary] if primary in files else []
    return [*ordered, *sorted((path for path in files if path not in ordered),
                              key=lambda path: path.relative_to(directory).as_posix())]


def _load_scope_files(paths, sources):
    document = {}
    for path in paths:
        with path.open(encoding="ascii") as stream:
            if len(path.parts) >= 4 and path.name == "runner.yaml" and path.parts[-4] == "runners":
                original = yaml.load(stream, Loader=EnvironmentLoader)
                runner = original["platform_ops"]["github_vmss_runners"]
                fragment = {"platform_ops": {"github_vmss_runners": {f"{path.parts[-3]}/{path.parts[-2]}": runner}}}
                merge(document, fragment, path)
            else:
                fragment = merge_document(document, stream, path)
        record_sources(fragment, path, sources)
    return document


def load_scope(root, scope, values_file=None, require_values=False, *, domain=None, paths=(), test_preparation=False):
    from deployment_contract import environment_registry
    registry = environment_registry(root / "scopes" / "registry.yml")
    environment = None
    if scope != "tenant":
        environment = registry["scopes"].get(scope)
        if not environment or not environment["enabled"]:
            raise ValueError("unknown or disabled configuration scope")
    if test_preparation and scope != "tenant":
        raise ValueError("Workload context requires tenant scope")
    sources = {}
    configuration_scope = environment["configuration_scope"] if environment else scope
    scope_path = root / "scopes" / configuration_scope
    if paths:
        raise ValueError("Explicit template paths are not permitted for scoped resolution")
    from deployment_contract import STACKS
    if domain not in STACKS:
        raise ValueError("A registered target domain is required")
    elif scope == "tenant" and domain not in STACKS[:3]:
        raise ValueError("Tenant scope requires a tenant target domain")
    elif scope != "tenant" and domain in STACKS[:3]:
        raise ValueError("Workload scope requires a workload target domain")
    else:
        permitted = registry["permitted_empty_branches"].get(scope, {}).get(domain, ())
        shared_paths = []
        if scope != "tenant" and domain == "services":
            shared_paths.extend((scope_path / "platform" / "platform.yaml", scope_path / "platform" / "budgets.yaml"))
        if scope != "tenant" and domain in {"platform", "avd"}:
            shared_images = scope_path / "services" / "shared-images"
            if shared_images.is_dir():
                shared_paths.extend(_domain_files(scope_path / "services", "shared-images"))
        configured_paths = (root / "scopes" / "global.yaml", scope_path / "env.yaml", *shared_paths, *_domain_files(scope_path, domain, permitted))
        document = _load_scope_files(configured_paths, sources)
    settings = document.get("global")
    if not isinstance(settings, dict) or settings.get("environment") != configuration_scope:
        raise ValueError(f"{scope} {scope_path}: global.environment must match the registered configuration scope")
    values_scope = environment["values_scope"] if environment else scope
    token_scope = values_scope.upper().replace("-", "_")
    explicit = values_file or os.environ.get(f"CONFIG_VALUES_{token_scope}_FILE")
    path = Path(explicit) if explicit else root / "values" / f"{values_scope}.yaml"
    if not explicit and not path.exists():
        if require_values:
            raise ValueError(f"{scope} {path}: required values file is missing")
        document["global"]["environment"] = scope
        return document
    locations = {}
    for token, location in token_locations(document):
        locations.setdefault(token, location)
    expected = locations.keys()
    if any(token not in SHARED and not token.startswith(f"__{token_scope}_") for token in expected):
        raise ValueError(f"{scope} {scope_path}: template contains a cross-scope placeholder")
    values = load_values(path, values_scope, expected, locations, sources, scope_wide=True)
    if require_values:
        values = resolve_greenfield_backend(scope, values, values_scope=values_scope)
    result = interpolate(document, values, scope, path, sources, test_preparation=test_preparation)
    result["global"]["environment"] = scope
    if require_values:
        def require_identifier(mapping, *keys):
            value = mapping.get(keys[-1]) if isinstance(mapping, dict) else None
            if not isinstance(value, str) or not value or TOKEN.search(value):
                source = sources.get(keys, scope_path)
                raise ValueError(f"{scope} {source} {'.'.join(keys)}: required identifier is unresolved (values file {path})")

        settings = result["global"]
        for key in ("tenant_id", "company_code", "country_code" if scope == "tenant" else "subscription_id"):
            require_identifier(settings, "global", key)
        if scope != "tenant":
            for key in ("resource_group_name", "storage_account_name", "container_name"):
                require_identifier(settings.get("state_backend"), "global", "state_backend", key)
    return result


def load_scope_domains(root, scope, values_file=None, require_values=False, *, test_preparation=False):
    """Resolve each bound domain separately, then assemble an inspection view."""
    from deployment_contract import deployment_order, environment_registry

    registry = environment_registry()
    bound = registry["bindings"].get(scope)
    if not isinstance(bound, dict):
        raise ValueError("Unknown scope bindings")
    result = {}

    def combine(target, fragment, path=()):
        for key, value in fragment.items():
            child = (*path, str(key))
            if key not in target:
                target[key] = value
            elif isinstance(target[key], dict) and isinstance(value, dict):
                combine(target[key], value, child)
            elif target[key] != value or type(target[key]) is not type(value):
                raise ValueError(f"Conflicting domain configuration at {'.'.join(child)}")

    for domain in deployment_order(registry["dependencies"]):
        if domain in bound:
            document = load_scope(root, scope, values_file, require_values,
                                  domain=domain, test_preparation=test_preparation)
            combine(result, document)
    return result


def security_gate(root):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root)

    entries = []
    for entry in filter(None, git("ls-files", "-z").decode("utf-8").split("\0")):
        if re.fullmatch(r"values/[a-z][a-z0-9-]*\.yaml", entry):
            raise ValueError(f"{entry}: operator values file is tracked")
        path = Path(entry)
        suffix = path.suffix.lower()
        if (suffix not in {".yaml", ".yml", ".json", ".tf", ".tfvars", ".hcl", ".sh", ".ps1"}
                and not entry.lower().endswith(".example.yaml")):
            continue
        entries.append(entry)
    indexed = BytesIO(subprocess.check_output(
        ["git", "cat-file", "--batch"], cwd=root,
        input="".join(f":{entry}\n" for entry in entries).encode("utf-8"),
    ))
    for entry in entries:
        path = Path(entry)
        header = indexed.readline().split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError(f"{entry}: unable to read indexed configuration")
        staged = indexed.read(int(header[2])).decode("ascii")
        indexed.read(1)
        working = root / path
        allowed = set()
        if "tests" in path.parts:
            allowed = {
                "00000000-0000-0000-0000-000000000000",
                "00000000-0000-0000-0000-000000000001",
                "00000000-0000-0000-0000-000000000002",
                "11111111-1111-1111-1111-111111111111",
                "22222222-2222-2222-2222-222222222222",
            }
        for text in (staged, working.read_text(encoding="ascii") if working.is_file() else ""):
            if {value.lower() for value in TRACKED_ID.findall(text)} - allowed:
                raise ValueError(f"{entry}: literal tenant or subscription identifier in tracked configuration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security-gate", action="store_true", required=True)
    parser.parse_args()
    try:
        security_gate(ROOT)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
