"""GitHub runner registration and instance cleanup invariants."""

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, replace


def valid_signature(secret: bytes, body: bytes, signature: str) -> bool:
    if not secret or secret.startswith(b"@Microsoft.KeyVault("):
        return False
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("ascii"), signature.encode("utf-8"))


def receive_webhook(secret, headers, body, repository_id, installation_id, receipts, queue, *, secondary_secret=b""):
    """Acknowledge only after durable receipt creation and a queue wakeup.

    Receipts remain available for the periodic reconciliation pass if queue
    delivery fails. The queue contains only the receipt key, never a payload.
    """
    if len(body) > 1024 * 1024:
        return 413
    signature = headers.get("X-Hub-Signature-256", "")
    primary_matches = valid_signature(secret, body, signature)
    secondary_matches = bool(secondary_secret) and valid_signature(secondary_secret, body, signature)
    if not (primary_matches or secondary_matches):
        return 401
    if headers.get("X-GitHub-Event") != "workflow_job":
        return 204
    try:
        delivery = str(uuid.UUID(headers["X-GitHub-Delivery"]))
        payload = json.loads(body)
        if payload["repository"]["id"] != repository_id or payload["installation"]["id"] != installation_id:
            return 403
        job = payload["workflow_job"]
        action = payload["action"]
        if action not in {"queued", "in_progress", "completed"}:
            return 204
        for field in ("id", "run_id", "run_attempt"):
            if type(job[field]) is not int or job[field] <= 0:
                return 400
    except (ValueError, KeyError, TypeError):
        return 400
    receipts.create_if_absent(delivery, {
        "job_id": job["id"],
        "run_id": job["run_id"],
        "run_attempt": job["run_attempt"],
        "action": action,
        "body_hash": hashlib.sha256(body).hexdigest(),
    })
    queue.wake(delivery)
    return 202


@dataclass(frozen=True)
class Instance:
    instance_id: str
    vm_id: str


@dataclass(frozen=True)
class Registration:
    instance: Instance
    generation: int
    name: str
    etag: str
    state: str = "reserved"
    runner_id: int | None = None


class ReconciliationRequired(RuntimeError):
    """An external operation may have succeeded and must be reconciled."""


@dataclass(frozen=True)
class DrainObservation:
    capacity: int
    instance_count: int
    pending_operations: int
    github_available: bool
    active_or_unknown_jobs: int
    remaining_registered_runners: int


def drain_confirmed(observation: DrainObservation) -> bool:
    return (
        observation.github_available
        and observation.capacity == 0
        and observation.instance_count == 0
        and observation.pending_operations == 0
        and observation.active_or_unknown_jobs == 0
        and observation.remaining_registered_runners == 0
    )


def issue_jit_config(registration, attested_instance, store, github):
    """Issue JIT once, after a durable runner/VM binding has been committed.

    The caller verifies attestation and holds the pool lease. compare_and_set
    uses the row ETag and returns the updated row, including its new ETag.
    """
    if registration.instance != attested_instance:
        raise PermissionError("Attestation does not match the reserved VM")
    if registration.state != "reserved" or not store.admits(registration.generation):
        raise ReconciliationRequired("Registration is closed or already attempted")

    pending = store.compare_and_set(registration, replace(registration, state="requesting"))
    # A network failure leaves the row in requesting, so a retry cannot call
    # GitHub again before reconciling the unique runner name.
    response = github.generate_jit_config(pending.name)
    runner = response["runner"]
    if runner["name"] != pending.name or type(runner["id"]) is not int or runner["id"] <= 0:
        raise ReconciliationRequired("GitHub returned an unexpected runner")
    bound = replace(pending, state="bound", runner_id=runner["id"])
    store.compare_and_set(pending, bound)
    if not store.admits(bound.generation):
        raise ReconciliationRequired("Pool stopped admitting runners")
    return response["encoded_jit_config"]


def registration_cleanup_allowed(registration, pool, age_minutes, timeout, jobs, github):
    """Only retire never-issued reservations or positively completed jobs."""
    if pool.state not in {"active", "draining"}:
        return False
    if registration.runner_id is None:
        if registration.state == "reserved":
            return pool.state == "draining" or age_minutes >= timeout
        return registration.state in {"deleting", "deleted"}
    if registration.state not in {"bound", "deleting", "deleted"}:
        return False
    matches = [job for job in jobs if job["runner_id"] == registration.runner_id]
    for job in matches:
        remote = github.get_job(job["job_id"])
        if (remote.get("id") != job["job_id"] or remote.get("status") != "completed"
                or remote.get("runner_id") != registration.runner_id):
            return False
    return bool(matches)


def delete_instance(registration, store, azure, github):
    """Delete a proven idle VM and verify capacity and surviving VM identities."""
    with store.pool_lease() as lease:
        if registration.state == "deleted" or not store.safe_to_delete(registration, github):
            return False
        if registration.runner_id is not None and not store.logs_flushed(registration):
            return False
        capacity, instances = azure.snapshot()
        target = registration.instance
        if target not in instances or capacity != len(instances):
            raise ReconciliationRequired("VMSS capacity or instance identity is uncertain")
        store.record_delete_intent(lease, registration)
        if callable(lease):
            lease()
        azure.delete_instance_and_wait(target.instance_id)
        after_capacity, after_instances = azure.wait_for_convergence()
        if after_capacity != capacity - 1 or after_instances != instances - {target}:
            store.block_pool(lease)
            raise ReconciliationRequired("VMSS did not converge to the expected surviving instances")
        if callable(lease):
            lease()
        store.confirm_vm_deleted(lease, registration)
        return True
