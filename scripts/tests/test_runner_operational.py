from datetime import datetime, timezone
from io import BytesIO
import hashlib
import hmac
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "modules/services/github-runners/runtime"))
from control import scale_from_jobs
from github_api import InstallationToken
from runner_lifecycle import receive_webhook

readiness = runpy.run_path(str(ROOT / "scripts/runner-operational-readiness.py"))
audit = runpy.run_path(str(ROOT / "scripts/runner-admin-audit.py"))


class RunnerOperationalTest(unittest.TestCase):
    def test_image_age_accepts_boundary_and_rejects_stale_and_future(self):
        now = datetime(2026, 1, 31, tzinfo=timezone.utc)
        readiness["check_image_age"]("2026-01-01T00:00:00Z", 30, now)
        for value in ("2025-12-31T23:59:59Z", "2026-02-01T00:00:00Z", "2026-01-01T00:00:00"):
            with self.assertRaises(ValueError):
                readiness["check_image_age"](value, 30, now)

    def test_production_capacity_is_clamped_and_excess_limit_rejected(self):
        store, azure, github = MagicMock(), Mock(), Mock()
        store.jobs.return_value = [{"job_id": n, "status": "queued"} for n in range(20)]
        store.list_registrations.return_value = []
        azure.snapshot.return_value = (0, set())
        github.get_job.return_value = {
            "status": "queued", "labels": ["self-hosted", "linux", "azure-private"],
            "created_at": "2000-01-01T00:00:00Z",
        }
        snapshot = scale_from_jobs(store, azure, github, 15, 15)
        self.assertEqual(snapshot["overdue_jobs"], 20)
        azure.scale_out.assert_called_once_with(15)
        azure.scale_out.reset_mock()
        azure.snapshot.return_value = (5, set())
        self.assertEqual(scale_from_jobs(store, azure, github, 15, 15)["overdue_jobs"], 20)
        azure.scale_out.assert_not_called()
        with self.assertRaises(ValueError):
            scale_from_jobs(store, azure, github, 16)

    def test_secondary_webhook_signature_is_accepted_only_when_configured(self):
        body = b"{}"
        signature = "sha256=" + hmac.new(b"secondary", body, hashlib.sha256).hexdigest()
        headers = {"X-Hub-Signature-256": signature}
        self.assertEqual(receive_webhook(b"primary", headers, body, 1, 1, Mock(), Mock()), 401)
        self.assertEqual(receive_webhook(b"primary", headers, body, 1, 1, Mock(), Mock(),
                                         secondary_secret=b"secondary"), 204)
        unresolved = b"@Microsoft.KeyVault(SecretUri=https://vault/secret)"
        signature = "sha256=" + hmac.new(unresolved, body, hashlib.sha256).hexdigest()
        self.assertEqual(receive_webhook(unresolved, {"X-Hub-Signature-256": signature},
                                         body, 1, 1, Mock(), Mock()), 401)

    def test_secondary_app_key_is_used_for_auth_rejection_only(self):
        token = InstallationToken(123, 456, "old", "new")
        token.app_jwt = Mock(side_effect=lambda key=None: key or "old")
        token._exchange = Mock(side_effect=[HTTPError("", 401, "", {}, BytesIO()), {"token": "installation", "expires_at": "2099-01-01T00:00:00Z"}])
        self.assertEqual(token(), "installation")
        self.assertEqual([call.args for call in token._exchange.call_args_list], [("old",), ("new",)])
        self.assertEqual(token(), "installation")
        self.assertEqual(token._exchange.call_count, 2)
        token.invalidate()
        token._exchange = Mock(side_effect=HTTPError("", 429, "", {}, BytesIO()))
        with self.assertRaises(HTTPError) as error:
            token()
        error.exception.close()
        token._exchange.assert_called_once_with("old")

    def test_audit_events_have_stable_ids_and_capture_saved_plan_hash(self):
        env = {"RUNNER_ACTION": "destroy", "RUNNER_SCOPE": "test", "RUNNER_INSTANCE": "we/runner-01", "RUNNER_AUDIT_ENVIRONMENT": "test-runner-destroy",
               "GITHUB_REPOSITORY": "org/repo", "GITHUB_RUN_ID": "5", "GITHUB_RUN_ATTEMPT": "1",
               "GITHUB_ACTOR": "operator"}
        event = audit["event"](env, "plan", "validated", "a" * 64)
        self.assertEqual(event["TargetState"], "destroyed")
        self.assertEqual(event["Actor"], "operator")
        self.assertEqual(event["Instance"], "we/runner-01")
        self.assertEqual(event["PlanHash"], "a" * 64)
        self.assertEqual(event["EventId"], audit["event"](env, "plan", "validated", "a" * 64)["EventId"])
        self.assertNotEqual(event["EventId"], audit["event"](env, "end", "0", "a" * 64)["EventId"])
        with self.assertRaises(ValueError):
            audit["event"](env, "plan", "validated", "malformed")
