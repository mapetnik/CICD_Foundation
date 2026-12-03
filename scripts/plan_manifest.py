"""Validate the versioned contract for a saved Terraform plan."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re

from deployment_contract import TERRAFORM_VERSION, binding, environment_registry, workflow_environment
from environment_config import load_config
from pathlib import Path


SCHEMA_VERSION = 1
MAX_AGE = timedelta(hours=24)
IDENTIFIERS = {"repository_id", "repository_owner_id", "run_id", "run_attempt"}
REVISIONS = {"workflow_sha", "job_workflow_sha", "commit_sha"}
HASHES = {"lockfile_sha256", "config_sha256", "plan_sha256"}
TEXT = {"repository", "workflow_ref", "job_workflow_ref", "scope", "stack",
        "environment", "terraform_version", "runner_platform", "runner_image", "region", "component"}
FIELDS = IDENTIFIERS | REVISIONS | HASHES | TEXT | {
    "schema_version", "backend", "providers", "state", "dependencies", "created_at", "expires_at",
}


def digest(data):
    return sha256(data).hexdigest()


def strict_json(text):
    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Duplicate manifest key")
        return result

    return json.loads(text, object_pairs_hook=pairs)


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def timestamp(value):
    if not matches(value, r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z"):
        raise ValueError("Expected UTC timestamp in the plan manifest")
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00")


def check_backend(backend, key):
    patterns = {
        "subscription_id": r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}",
        "storage_account_name": r"[a-z0-9]{3,24}",
        "resource_group_name": r"[a-zA-Z0-9_.()-]{1,90}",
        "container_name": r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]",
    }
    if (not isinstance(backend, dict) or backend.keys() != patterns.keys() | {"key"}
            or backend["key"] != key
            or not all(matches(backend[name], pattern) for name, pattern in patterns.items())):
        raise ValueError("Invalid manifest backend binding")


def check_state(state, backend, created):
    required = {"backend", "lineage", "serial", "content_sha256", "captured_at"}
    optional = {"etag", "version_id"}
    if (not isinstance(state, dict) or not required <= state.keys() <= required | optional
            or state["backend"] != backend
            or not matches(state["lineage"], r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")
            or type(state["serial"]) is not int or state["serial"] < 0
            or not matches(state["content_sha256"], r"[0-9a-f]{64}")
            or any(not matches(state[name], r"[ -~]{1,256}") for name in optional & state.keys())
            or timestamp(state["captured_at"]) > created):
        raise ValueError("Invalid manifest state fingerprint")


def validate_manifest(manifest, *, now=None):
    if (not isinstance(manifest, dict) or manifest.keys() != FIELDS
            or type(manifest["schema_version"]) is not int
            or manifest["schema_version"] != SCHEMA_VERSION):
        raise ValueError("Invalid plan manifest schema")
    if (any(type(manifest[field]) is not int or manifest[field] < 1 for field in IDENTIFIERS)
            or manifest["run_attempt"] != 1
            or any(not matches(manifest[field], r"[0-9a-f]{40}") for field in REVISIONS)
            or any(not matches(manifest[field], r"[0-9a-f]{64}") for field in HASHES)
            or any(not matches(manifest[field], r"[!-~]{1,512}") for field in TEXT)):
        raise ValueError("Invalid plan manifest context")
    scope, stack = manifest["scope"], manifest["stack"]
    _, key = binding(scope, stack)
    if (manifest["environment"] != workflow_environment(scope, "plan")
            or manifest["terraform_version"] != TERRAFORM_VERSION):
        raise ValueError("Unexpected plan environment or Terraform version")
    regions = load_config(Path(__file__).resolve().parents[1] / "scopes" / "global.yaml")["tenant"]["naming_standards"]["region_short_codes"]
    if manifest["region"] != "all" and (scope == "tenant" or manifest["region"] not in regions):
        raise ValueError("Unsupported plan region")
    providers = manifest["providers"]
    if not isinstance(providers, dict) or not providers or not all(
        matches(address, r"registry\.terraform\.io/[a-z0-9_-]+/[a-z0-9_-]+")
        and matches(version, r"\d+\.\d+\.\d+") for address, version in providers.items()
    ):
        raise ValueError("Invalid manifest provider selections")
    created = timestamp(manifest["created_at"])
    expires = timestamp(manifest["expires_at"])
    now = now if now is not None else datetime.now(timezone.utc)
    if not created <= now < expires or expires - created > MAX_AGE:
        raise ValueError("Invalid or expired plan manifest lifetime")
    backend = manifest["backend"]
    check_backend(backend, key)
    check_state(manifest["state"], backend, created)
    dependencies = manifest["dependencies"]
    expected_dependencies = set(environment_registry()["dependencies"][stack])
    if not isinstance(dependencies, dict) or set(dependencies) != expected_dependencies:
        raise ValueError("Unknown plan manifest state dependency")
    for dependency in expected_dependencies:
        _, dependency_key = binding(scope, dependency)
        check_state(dependencies[dependency], dict(backend, key=dependency_key), created)
    return manifest
