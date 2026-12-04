import hashlib
import hmac
import json
import sys
import unittest
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules/services/github-runners/runtime"))

from control import bootstrap_runner, reconcile_receipt, scale_from_jobs
from pool_state import PoolState
from runner_lifecycle import Instance, Registration, delete_instance, receive_webhook


class RunnerExecutionTest(unittest.TestCase):
    def test_pool_label_isolates_scaling_and_suspension(self):
        stores = [Mock(), Mock()]
        azures = [Mock(), Mock()]
        for store, azure in zip(stores, azures, strict=True):
            store.get_pool.return_value = PoolState(generation=1)
            store.pool_lease.return_value = nullcontext(Mock())
            store.jobs.return_value = [{"job_id": 3, "status": "queued", "runner_id": 0}]
            store.list_registrations.return_value = []
            azure.snapshot.return_value = (0, set())
        clients = [Mock(), Mock()]
        for client, label in zip(clients, ("pool-we-runner-01", "pool-ne-runner-02"), strict=True):
            client.pool_label = label
            client.get_job.return_value = {"id": 3, "status": "queued", "labels": ["self-hosted", "linux", "azure-private", "pool-we-runner-01"]}
        scale_from_jobs(stores[0], azures[0], clients[0], 5)
        scale_from_jobs(stores[1], azures[1], clients[1], 5)
        azures[0].scale_out.assert_called_once_with(1)
        azures[1].scale_out.assert_not_called()
        stores[0].get_pool.return_value = PoolState(state="drained", generation=2, suspension_requested=True)
        azures[0].reset_mock()
        scale_from_jobs(stores[0], azures[0], clients[0], 5)
        azures[0].scale_out.assert_not_called()

    def test_webhook_to_scale_jit_and_log_gated_cleanup(self):
        store, github, azure, queue = Mock(), Mock(), Mock(), Mock()
        store.get_pool.return_value = PoolState(generation=1)
        store.pool_lease.return_value = nullcontext(Mock())
        delivery = "f47ac10b-58cc-4372-a567-0e02b2c3d479"
        body = json.dumps({"repository": {"id": 1}, "installation": {"id": 2},
                           "workflow_job": {"id": 3, "run_id": 4, "run_attempt": 1},
                           "action": "queued"}).encode()
        signature = "sha256=" + hmac.new(b"key", body, hashlib.sha256).hexdigest()
        self.assertEqual(receive_webhook(b"key", {
            "X-Hub-Signature-256": signature, "X-GitHub-Event": "workflow_job",
            "X-GitHub-Delivery": delivery,
        }, body, 1, 2, store, queue), 202)
        queue.wake.assert_called_once_with(delivery)
        store.read_pending_receipt.return_value = store.create_if_absent.call_args.args[1]
        github.get_job.return_value = {"id": 3, "run_id": 4, "status": "queued",
                                       "labels": ["self-hosted", "linux", "azure-private"]}
        reconcile_receipt(delivery, store, github)
        store.apply_job_and_commit_receipt.assert_called_once()
        store.jobs.return_value = [{"job_id": 3, "status": "queued", "runner_id": 0}]
        store.list_registrations.return_value = []
        azure.snapshot.return_value = (0, set())
        github.permits_run.return_value = True
        scale_from_jobs(store, azure, github, 5)
        azure.scale_out.assert_called_once_with(1)

        instance = Instance("0", "vm")
        reservation = Registration(instance, 1, "runner", "etag")
        store.get_challenge.return_value = SimpleNamespace(instance_id="0")
        azure.get_instance.return_value = instance
        store.registration_for.return_value = reservation
        store.consume_challenge.side_effect = [True, False]
        store.compare_and_set.side_effect = lambda prior, updated: updated
        github.generate_jit_config.return_value = {"runner": {"id": 7, "name": "runner"},
                                                   "encoded_jit_config": "opaque"}
        request = {"token": "managed-identity-token", "document": {}, "challenge_id": "nonce"}
        settings = SimpleNamespace(tenant_id="tenant", audience="api://control", principal_id="principal",
                                   imds_signer_bundle="azure.pem", subscription_id="subscription")
        with (patch("control.verify_entra_token") as entra,
              patch("control.signed_imds_claims", return_value={}),
              patch("control.verify_instance_claims", return_value=instance)):
            now = datetime.now(timezone.utc)
            self.assertEqual(bootstrap_runner(request, settings, store, azure, github, now), "opaque")
            self.assertEqual(store.compare_and_set.call_args.args[1].runner_id, 7)
            entra.assert_called_once()
            with self.assertRaises(PermissionError):
                bootstrap_runner(request, settings, store, azure, github, now)
        github.generate_jit_config.assert_called_once_with("runner")

        registration = store.compare_and_set.call_args.args[1]
        store.safe_to_delete.return_value = True
        store.logs_flushed.side_effect = [False, True]
        azure.snapshot.return_value = (1, {instance})
        azure.wait_for_convergence.return_value = (0, set())
        self.assertFalse(delete_instance(registration, store, azure, github))
        azure.delete_instance_and_wait.assert_not_called()
        self.assertTrue(delete_instance(registration, store, azure, github))
        azure.delete_instance_and_wait.assert_called_once_with("0")
