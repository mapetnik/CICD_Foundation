import hashlib
import hmac
import json
import sys
import unittest
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules/services/github-runners/runtime"))
from runner_lifecycle import (
    DrainObservation,
    Instance,
    ReconciliationRequired,
    Registration,
    delete_instance,
    drain_confirmed,
    issue_jit_config,
    registration_cleanup_allowed,
    receive_webhook,
    valid_signature,
)


class RunnerLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.registration = Registration(Instance("1", "vm-a"), 1, "runner-a", "etag")
        self.store = Mock()
        self.store.admits.return_value = True
        self.store.compare_and_set.side_effect = lambda old, new: new
        self.github = Mock()

    def test_registration_timeout_never_retires_an_uncertain_jit_request(self):
        from pool_state import PoolState
        pool = PoolState()
        for state, age, allowed in (("reserved", 14, False), ("reserved", 15, True),
                                    ("requesting", 60, False), ("deleting", 60, True)):
            self.assertEqual(registration_cleanup_allowed(
                replace(self.registration, state=state), pool, age, 15, [], self.github), allowed)
        self.assertFalse(registration_cleanup_allowed(
            self.registration, PoolState(state="blocked"), 60, 15, [], self.github))

    def test_cleanup_requires_every_matching_job_to_be_completed(self):
        from pool_state import PoolState
        runner = replace(self.registration, state="bound", runner_id=42)
        jobs = [{"runner_id": 42, "job_id": i} for i in (1, 2)]
        self.github.get_job.side_effect = [
            {"id": 1, "runner_id": 42, "status": "completed"},
            {"id": 2, "runner_id": 42, "status": "in_progress"},
        ]
        self.assertFalse(registration_cleanup_allowed(runner, PoolState(), 60, 15, jobs, self.github))

    def test_signature_authenticates_the_original_body(self):
        body = b'{"action":"queued"}'
        signature = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
        self.assertTrue(valid_signature(b"secret", body, signature))
        self.assertFalse(valid_signature(b"secret", body + b" ", signature))

    def test_drain_fails_closed_on_active_runner_or_unavailable_github(self):
        empty = DrainObservation(0, 0, 0, True, 0, 0)
        self.assertTrue(drain_confirmed(empty))
        self.assertFalse(drain_confirmed(replace(empty, capacity=1, instance_count=1)))
        self.assertFalse(drain_confirmed(replace(empty, github_available=False)))
        self.assertFalse(drain_confirmed(replace(empty, active_or_unknown_jobs=1)))

    def test_duplicate_webhook_uses_same_durable_receipt_key(self):
        receipts, queue = Mock(), Mock()
        body = json.dumps({
            "repository": {"id": 1},
            "installation": {"id": 2},
            "workflow_job": {"id": 3, "run_id": 4, "run_attempt": 1},
            "action": "queued",
        }).encode()
        delivery = "f47ac10b-58cc-4372-a567-0e02b2c3d479"
        headers = {
            "X-Hub-Signature-256": "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest(),
            "X-GitHub-Event": "workflow_job",
            "X-GitHub-Delivery": delivery,
        }
        for _ in range(2):
            self.assertEqual(receive_webhook(b"secret", headers, body, 1, 2, receipts, queue), 202)
        self.assertEqual(receipts.create_if_absent.call_args_list[0], receipts.create_if_absent.call_args_list[1])
        self.assertEqual(queue.wake.call_args.args, (delivery,))

    def test_runner_id_is_committed_before_jit_is_returned(self):
        self.github.generate_jit_config.return_value = {
            "runner": {"name": "runner-a", "id": 42},
            "encoded_jit_config": "config",
        }
        result = issue_jit_config(self.registration, self.registration.instance, self.store, self.github)
        self.assertEqual(result, "config")
        pending, bound = self.store.compare_and_set.call_args.args
        self.assertEqual(pending.state, "requesting")
        self.assertEqual((bound.runner_id, bound.instance), (42, self.registration.instance))

    def test_failed_binding_commit_never_returns_jit(self):
        self.github.generate_jit_config.return_value = {
            "runner": {"name": "runner-a", "id": 42},
            "encoded_jit_config": "config",
        }
        commits = iter((True, False))

        def compare_and_set(old, new):
            if not next(commits):
                raise ReconciliationRequired("ETag mismatch")
            return new

        self.store.compare_and_set.side_effect = compare_and_set
        with self.assertRaises(ReconciliationRequired):
            issue_jit_config(self.registration, self.registration.instance, self.store, self.github)

    def test_suspend_between_binding_and_delivery_prevents_jit(self):
        self.github.generate_jit_config.return_value = {
            "runner": {"name": "runner-a", "id": 42},
            "encoded_jit_config": "config",
        }
        self.store.admits.side_effect = (True, False)
        with self.assertRaises(ReconciliationRequired):
            issue_jit_config(self.registration, self.registration.instance, self.store, self.github)
        self.assertEqual(self.store.compare_and_set.call_args.args[1].runner_id, 42)

    def test_lost_response_requires_reconciliation_before_retry(self):
        self.github.generate_jit_config.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            issue_jit_config(self.registration, self.registration.instance, self.store, self.github)
        pending = self.store.compare_and_set.call_args.args[1]
        with self.assertRaises(ReconciliationRequired):
            issue_jit_config(pending, pending.instance, self.store, self.github)
        self.github.generate_jit_config.assert_called_once()

    def test_replacement_vm_blocks_the_pool(self):
        self.store.pool_lease.return_value = nullcontext("lease")
        self.store.safe_to_delete.return_value = True
        azure = Mock()
        survivor = Instance("2", "vm-b")
        azure.snapshot.return_value = (2, {self.registration.instance, survivor})
        azure.wait_for_convergence.return_value = (2, {survivor, Instance("3", "vm-c")})
        with self.assertRaises(ReconciliationRequired):
            delete_instance(self.registration, self.store, azure, self.github)
        azure.delete_instance_and_wait.assert_called_once_with("1")
        self.store.block_pool.assert_called_once_with("lease")
        self.store.confirm_vm_deleted.assert_not_called()
