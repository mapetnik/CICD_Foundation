import sys
import unittest
from io import BytesIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from contextlib import nullcontext

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules/services/github-runners/runtime"))

from attestation import verify_instance_claims
from administration import authorize_destroy, execute_destroy
from control import reconcile_receipt, replay_outbox
from github_api import GithubRunnerAPI
from pool_state import PoolState, approve_destroy, begin_drain, finish_drain, record_destroyed, resume_suspended
from reaper import reap
from runner_lifecycle import DrainObservation, Instance, Registration, ReconciliationRequired


class RunnerPoolStateTest(unittest.TestCase):
    now = datetime(2026, 11, 24, tzinfo=timezone.utc)
    empty = DrainObservation(0, 0, 0, True, 0, 0)

    def test_suspend_blocks_admission_and_keeps_reaper_until_empty(self):
        draining = begin_drain(PoolState(), self.now, 10, suspend=True)
        self.assertFalse(draining.accepts_jobs)
        self.assertFalse(draining.reaper_paused)
        alarm = Mock()
        busy = DrainObservation(1, 1, 0, True, 1, 1)
        self.assertEqual(finish_drain(draining, busy, self.now + timedelta(minutes=10), alarm), draining)
        alarm.assert_called_once_with("drain_timeout")
        drained = finish_drain(draining, self.empty, self.now, alarm)
        self.assertTrue(drained.reaper_paused)
        with self.assertRaises(ReconciliationRequired):
            approve_destroy(drained, self.empty, "a" * 64)
        self.assertTrue(resume_suspended(drained).accepts_jobs)

    def test_destroy_requires_fresh_observation_and_exact_plan_hash(self):
        draining = begin_drain(PoolState(), self.now, 10, suspend=False)
        with self.assertRaises(ReconciliationRequired):
            approve_destroy(draining, self.empty, "a" * 64)
        drained = finish_drain(draining, self.empty, self.now, Mock())
        unavailable = DrainObservation(0, 0, 0, False, 0, 0)
        with self.assertRaises(ReconciliationRequired):
            approve_destroy(drained, unavailable, "a" * 64)
        approved = approve_destroy(drained, self.empty, "a" * 64)
        with self.assertRaises(ReconciliationRequired):
            record_destroyed(approved, "b" * 64, True)
        self.assertEqual(record_destroyed(approved, "a" * 64, True).state, "destroyed")

    def test_attested_claims_match_nonce_and_arm_vm_id(self):
        instance = Instance("4", "00000000-0000-0000-0000-000000000001")
        subscription = "00000000-0000-0000-0000-000000000002"
        challenge = SimpleNamespace(nonce="12345", created_at=self.now, expires_at=self.now + timedelta(minutes=1))
        claims = {
            "nonce": challenge.nonce,
            "vmId": instance.vm_id,
            "subscriptionId": subscription,
            "timeStamp": {
                "createdOn": self.now.isoformat(),
                "expiresOn": challenge.expires_at.isoformat(),
            },
        }
        self.assertEqual(verify_instance_claims(claims, challenge, instance, subscription, self.now), instance)
        for changed in ({"nonce": "54321"}, {"vmId": subscription}, {"subscriptionId": instance.vm_id}):
            with self.assertRaises(PermissionError):
                verify_instance_claims(claims | changed, challenge, instance, subscription, self.now)

    def test_outbox_and_worker_reconcile_a_stale_delivery(self):
        store, queue, github = Mock(), Mock(), Mock()
        store.pending_delivery_ids.return_value = ["delivery"]
        store.pool_lease.return_value = nullcontext()
        receipt = {"job_id": 4, "run_id": 5, "action": "queued"}
        job = {"id": 4, "run_id": 5, "status": "completed"}
        store.read_pending_receipt.side_effect = [receipt, None]
        github.get_job.return_value = job
        replay_outbox(store, queue)
        queue.wake.assert_called_once_with("delivery")
        reconcile_receipt("delivery", store, github)
        reconcile_receipt("delivery", store, github)
        store.apply_job_and_commit_receipt.assert_called_once_with(receipt, job)

    def test_reaper_pauses_only_after_confirmed_suspend(self):
        store, azure, github, emit = Mock(), Mock(), Mock(), Mock()
        draining = begin_drain(PoolState(), self.now, 10, suspend=True)
        store.get_pool.return_value = finish_drain(draining, self.empty, self.now, emit)
        reap(store, azure, github, emit)
        azure.snapshot.assert_not_called()

    def test_reaper_removes_confirmed_unregistered_vm_record(self):
        store, azure, github, emit = Mock(), Mock(), Mock(), Mock()
        store.get_pool.return_value = PoolState()
        registration = Registration(Instance("1", "vm-a"), 1, "runner-a", "etag", "deleted")
        store.list_registrations.return_value = [registration]
        store.pool_lease.return_value = nullcontext(Mock())
        store.safe_to_delete.return_value = True
        azure.snapshot.return_value = (0, set())
        reap(store, azure, github, emit)
        store.confirm_registration_removed.assert_called_once_with(registration)
        github.delete_runner_if_present.assert_not_called()

    def test_admin_execution_refuses_tampered_saved_plan(self):
        store = Mock()
        state = finish_drain(
            begin_drain(PoolState(), self.now, 10, suspend=False),
            self.empty, self.now, Mock(),
        )
        store.transition.side_effect = lambda change: change(state)
        state = authorize_destroy(store, lambda: self.empty, BytesIO(b"approved plan"))
        apply = Mock()
        with self.assertRaises(ReconciliationRequired):
            execute_destroy(store, lambda: self.empty, BytesIO(b"other plan"), apply, lambda: True)
        apply.assert_not_called()
        result = execute_destroy(store, lambda: self.empty, BytesIO(b"approved plan"), apply, lambda: True)
        self.assertEqual(result.state, "destroyed")
        apply.assert_called_once()

    def test_admin_lock_removal_runs_only_after_authorized_hash_and_confirmed_drain(self):
        store = Mock()
        state = begin_drain(PoolState(), self.now, 10, suspend=False)
        store.transition.side_effect = lambda change: change(state)
        plan = BytesIO(b"saved plan containing the dedicated lock delete")
        remove_lock_and_apply = Mock()
        with self.assertRaises(ReconciliationRequired):
            execute_destroy(store, lambda: self.empty, plan, remove_lock_and_apply, lambda: True)
        remove_lock_and_apply.assert_not_called()
        state = finish_drain(state, self.empty, self.now, Mock())
        state = authorize_destroy(store, lambda: self.empty, plan)
        self.assertEqual(
            execute_destroy(store, lambda: self.empty, plan, remove_lock_and_apply, lambda: True).state,
            "destroyed",
        )
        remove_lock_and_apply.assert_called_once_with(plan)

    def test_jit_rest_adapter_targets_organization_and_private_group(self):
        github = GithubRunnerAPI("organization", "repository", 7, Mock())
        github._request = Mock(return_value={"runner": {"id": 10}})
        github.generate_jit_config("runner-1")
        method, path, body = github._request.call_args.args
        self.assertEqual((method, path), ("POST", "/orgs/organization/actions/runners/generate-jitconfig"))
        self.assertEqual(body["runner_group_id"], 7)
        self.assertIn("azure-private", body["labels"])

    def test_runner_count_filters_other_pools(self):
        github = GithubRunnerAPI("organization", "repository", 7, Mock(), pool_label="pool-we-runner-01")
        github._request = Mock(return_value={"runners": [
            {"labels": [{"name": "pool-we-runner-01"}]},
            {"labels": [{"name": "pool-ne-runner-02"}]},
        ]})
        self.assertEqual(github.group_runner_count(), 1)
        github._request.return_value["runners"].append({"labels": [{"name": "self-hosted"}]})
        self.assertEqual(github.group_runner_count(), 2)

    def test_destroying_one_pool_keeps_other_pool_active(self):
        pools = {"we/runner-01": PoolState(), "ne/runner-02": PoolState()}
        stores = {}
        for key in pools:
            store = Mock()
            def transition(change, key=key):
                pools[key] = change(pools[key])
                return pools[key]
            store.transition.side_effect = transition
            stores[key] = store
        pools["we/runner-01"] = finish_drain(
            begin_drain(pools["we/runner-01"], self.now, 10, suspend=False), self.empty, self.now, Mock())
        saved = BytesIO(b"we pool plan")
        authorize_destroy(stores["we/runner-01"], lambda: self.empty, saved)
        delete = Mock()
        execute_destroy(stores["we/runner-01"], lambda: self.empty, saved, delete, lambda: True)
        self.assertEqual(pools["we/runner-01"].state, "destroyed")
        self.assertTrue(pools["ne/runner-02"].accepts_jobs)
        stores["ne/runner-02"].transition.assert_not_called()
        delete.assert_called_once()
        for key in pools:
            github = GithubRunnerAPI("organization", "repository", 7, Mock(), pool_label="pool-" + key.replace("/", "-"))
            github._request = Mock(return_value={})
            github.generate_jit_config("runner")
            self.assertIn("pool-" + key.replace("/", "-"), github._request.call_args.args[2]["labels"])
