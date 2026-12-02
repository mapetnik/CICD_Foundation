"""Enforce the reviewed Azure write-exclusion prerequisite for native APPLY."""

from datetime import datetime, timedelta, timezone
import re

from deployment_contract import binding, workflow_environment
from plan_manifest import check_backend, strict_json, timestamp


CONTROLS = {
    "coordinated_apply_only",
    "external_delete_overwrite_restore_denied",
    "external_lease_mutation_denied",
    "shared_key_and_unreviewed_sas_denied",
    "recovery_and_admin_writers_frozen",
}
RECORD = {
    "approval_id", "repository_id", "commit_sha", "environment", "scope", "stack",
    "apply_client_id", "backend", "dependencies", "controls", "reviewed_at", "expires_at",
}


def require_apply_controls(manifest, raw, client_id, *, now=None, environment=None):
    """An Environment-owned record gates dispatch. It does not inspect Azure."""
    try:
        records = strict_json(raw)
        stack, scope = manifest["stack"], manifest["scope"]
        _, key = binding(scope, stack)
        backend = manifest["backend"]
        check_backend(backend, key)
        approval = records[stack]
        if not isinstance(records, dict) or not isinstance(approval, dict) or approval.keys() != RECORD:
            raise ValueError
        expected = {name: manifest[name] for name in ("repository_id", "commit_sha", "scope", "stack", "backend")}
        expected["environment"] = environment or workflow_environment(scope, "apply")
        expected["apply_client_id"] = client_id.lower()
        expected["dependencies"] = {
            name: fingerprint["backend"] for name, fingerprint in manifest["dependencies"].items()
        }
        now = now or datetime.now(timezone.utc)
        reviewed = timestamp(approval["reviewed_at"])
        expiry = timestamp(approval["expires_at"])
        if (not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,63}", approval["approval_id"])
                or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", expected["apply_client_id"])
                or any(approval[name] != value for name, value in expected.items())
                or not isinstance(approval["controls"], dict) or approval["controls"].keys() != CONTROLS
                or any(value is not True for value in approval["controls"].values())
                or not reviewed <= now < expiry <= reviewed + timedelta(hours=24)):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("APPLY blocked: missing, expired or mismatched Azure write-exclusion approval") from exc
