"""Enforce the reviewed Azure write-exclusion prerequisite for native APPLY."""

from datetime import datetime, timedelta, timezone
import re

from deployment_contract import binding, environment_registry, workflow_environment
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


def require_apply_controls(manifest, raw, client_id, *, now=None, environment=None, dispatch=None):
    """Require independent exclusion evidence or explicit nonproduction risk acceptance."""
    # A missing record may use the nonproduction path only for one explicitly
    # selected domain on a protected, first-attempt manual APPLY. A malformed
    # or expired existing record never falls back to this path.
    if raw == "" and dispatch and dispatch.get("ACCEPT_NONPRODUCTION_STATE_RISK") == "true":
        scope, stack = manifest["scope"], manifest["stack"]
        entry = environment_registry()["scopes"].get(scope, {})
        if (scope != "tenant" and scope != "prod" and entry.get("enabled") is True
                and entry.get("security_profile") == "nonproduction"
                and entry.get("allow_self_review") is True
                and dispatch.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
                and dispatch.get("GITHUB_RUN_ATTEMPT") == "1"
                and dispatch.get("GITHUB_REF") == "refs/heads/main"
                and dispatch.get("GITHUB_REF_PROTECTED") == "true"
                and dispatch.get("REQUESTED_SCOPE") == scope
                and dispatch.get("REQUESTED_STACK") == stack
                and dispatch.get("REQUESTED_ACTION") == "apply"
                and dispatch.get("TARGET_ENVIRONMENT") == workflow_environment(scope, "apply")):
            _, key = binding(scope, stack)
            check_backend(manifest["backend"], key)
            if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", client_id.lower()):
                raise ValueError("Invalid nonproduction APPLY identity")
            return "nonproduction-risk-accepted"
        raise ValueError("Nonproduction State risk acceptance is not valid for this dispatch")
    # The strict production/tenant record and its validation remain unchanged.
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
