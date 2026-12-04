"""Reconcile durable GitHub receipts and bootstrap a single Azure runner."""

from datetime import datetime, timezone

from attestation import signed_imds_claims, verify_entra_token, verify_instance_claims
from runner_lifecycle import ReconciliationRequired, issue_jit_config


def bootstrap_runner(request, settings, store, azure, github, now):
    verify_entra_token(request["token"], settings.tenant_id, settings.audience, settings.principal_id)
    claims = signed_imds_claims(request["document"], settings.imds_signer_bundle)
    with store.pool_lease():
        challenge = store.get_challenge(request["challenge_id"])
        instance = azure.get_instance(challenge.instance_id)
        verified = verify_instance_claims(claims, challenge, instance, settings.subscription_id, now)
        registration = store.registration_for(verified)
        if not store.consume_challenge(challenge):
            raise PermissionError("IMDS challenge was already used")
        return issue_jit_config(registration, verified, store, github)


def reconcile_receipt(delivery, store, github):
    """Refresh GitHub truth before advancing a receipt, including stale events."""
    with store.pool_lease():
        receipt = store.read_pending_receipt(delivery)
        if receipt is None:
            return
        job = github.get_job(receipt["job_id"])
        if job["id"] != receipt["job_id"] or job["run_id"] != receipt["run_id"]:
            raise ReconciliationRequired("GitHub returned a different job")
        store.apply_job_and_commit_receipt(receipt, job)
        return job


def replay_outbox(receipts, queue):
    for delivery in receipts.pending_delivery_ids():
        queue.wake(delivery)


def queued_minutes(job, now, first_seen=None):
    created = job.get("created_at") or first_seen
    if not created:
        return 0
    return max(0, (now - datetime.fromisoformat(created.replace("Z", "+00:00"))).total_seconds() / 60)


def scale_from_jobs(store, azure, github, limit, queue_timeout=None):
    if type(limit) is not int or not 1 <= limit <= 15:
        raise ValueError("Expected a runner capacity limit between 1 and 15")
    with store.pool_lease() as current:
        pool = store.get_pool()
        if not pool.accepts_jobs:
            return
        capacity, instances = azure.snapshot()
        converged = capacity == len(instances)
        if converged:
            for instance in instances:
                store.reserve(instance, pool.generation)
        queued = 0
        overdue = 0
        now = datetime.now(timezone.utc)
        for row in store.jobs():
            if row["status"] in {"queued", "in_progress"}:
                job = github.get_job(row["job_id"])
                store.apply_job(job)
                required = {"self-hosted", "linux", "azure-private"}
                if isinstance(github.pool_label, str) and github.pool_label:
                    required.add(github.pool_label)
                if job["status"] == "queued" and required <= set(job.get("labels", [])):
                    queued += 1
                    if queue_timeout is not None and queued_minutes(job, now, row.get("queued_at")) >= queue_timeout:
                        overdue += 1
        runner_ids = {row.runner_id for row in store.list_registrations() if row.instance in instances}
        busy = sum(row["status"] == "in_progress" and row["runner_id"] in runner_ids for row in store.jobs())
        desired = min(limit, busy + queued)
        if converged and desired > capacity:
            current()
            azure.scale_out(desired)
        snapshot = {"active": busy, "queued": queued, "capacity": capacity}
        if queue_timeout is not None:
            snapshot["overdue_jobs"] = overdue
        return snapshot
