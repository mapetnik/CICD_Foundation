"""Offline fault injection at the existing backend and native command boundaries."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_runtime_validation as fixture
from deployment_contract import binding
import secure_rollout
from state_fingerprint import read_fingerprint
from state_integrity_guard import CONTROLS, require_apply_controls


STACK = "network"
BACKEND = dict(fixture.BACKEND, key=binding("test", STACK)[1])
CLIENT = "00000000-0000-0000-0000-000000000011"


def stamp(instant):
    return instant.isoformat().replace("+00:00", "Z")


class BlobSimulation:
    def __init__(self):
        self.state = json.loads(fixture.STATE)
        self.etag = "fixture-1"
        self.version = "v1"
        self.lease = False
        self.failure = None
        self.mutations = []
        self.denied = []

    def cli(self, args, **_):
        operation = args[3]
        if args[args.index("--name") + 1] != BACKEND["key"] or operation not in {"show", "download"}:
            raise AssertionError("Unexpected Azure CLI operation")
        if self.failure is not None:
            if self.failure == "unavailable":
                raise subprocess.TimeoutExpired(args, 30)
            return subprocess.CompletedProcess(args, 1, b"", self.failure.encode())
        body = json.dumps(self.state).encode()
        response = {}
        if operation == "download":
            assert args[args.index("--if-match") + 1] == self.etag
            Path(args[args.index("--file") + 1]).write_bytes(body)
        else:
            response = {"versionId": self.version, "properties": {
                "etag": self.etag, "contentLength": len(body),
                "lease": {"status": "locked" if self.lease else "unlocked", "state": "available"},
            }}
        return subprocess.CompletedProcess(args, 0, json.dumps(response).encode(), b"")

    def external_attempt(self, operation):
        # An explicit assumption of the approved Azure enforcement model.
        self.denied.append(operation)
        return False


class StateIntegrityGuardTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.blob = BlobSimulation()
        self.manifest = {
            "scope": "test", "stack": STACK, "backend": BACKEND, "repository_id": 11,
            "commit_sha": "a" * 40,
            "state": read_fingerprint(BACKEND, invoke=self.blob.cli), "dependencies": {},
        }
        self.approval = {name: self.manifest[name] for name in (
            "scope", "stack", "backend", "repository_id", "commit_sha", "dependencies",
        )}
        self.approval.update(approval_id="CHANGE-123", apply_client_id=CLIENT, environment="test",
                             controls=dict.fromkeys(CONTROLS, True),
                             reviewed_at=stamp(self.now - timedelta(minutes=1)),
                             expires_at=stamp(self.now + timedelta(minutes=30)))

    def exercise(self, *, prepare=None, native=None, approved=True, mode="apply",
                 risk=False, convergence=None):
        self.stages = []
        observations = 0
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            permit = json.dumps({STACK: self.approval}) if approved else ""
            env = {
                "SECURE_ROLE": "apply", "STATE_INTEGRITY_APPROVALS": permit,
                "EXPECTED_ROLE_CLIENT_ID": CLIENT, "ARM_CLIENT_ID": CLIENT, "ARM_TENANT_ID": "fixture",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://fixture.invalid",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "mock",
            }

            if risk:
                env.update(STATE_INTEGRITY_APPROVALS="", ACCEPT_NONPRODUCTION_STATE_RISK="true",
                           GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_RUN_ATTEMPT="1",
                           GITHUB_REF="refs/heads/main", GITHUB_REF_PROTECTED="true",
                           REQUESTED_SCOPE="test", REQUESTED_STACK=STACK, REQUESTED_ACTION="apply",
                           TARGET_ENVIRONMENT="test")

            def verified(*_):
                (directory / "backend.json").write_bytes(fixture.metadata(key=BACKEND["key"]))
                return self.manifest

            def state(*_, **__):
                nonlocal observations
                observations += 1
                self.stages.append(f"snapshot-{observations}")
                if prepare:
                    prepare(observations)
                return {"state": read_fingerprint(BACKEND, invoke=self.blob.cli), "dependencies": {}}

            def command(argv, **kwargs):
                if argv[0] == "bash":
                    return subprocess.CompletedProcess(argv, 0, b"", b"")
                self.assertEqual(argv[0], "terraform")
                operation = argv[2]
                self.assertIn(operation, {"init", "version", "apply", "plan"})
                self.stages.append(operation)
                if operation == "plan":
                    self.assertIn("-lock=false" if risk else "-lock=true", argv)
                    self.assertNotIn("-lock=true" if risk else "-lock=false", argv)
                    self.assertIn("-detailed-exitcode", argv)
                    if convergence:
                        return subprocess.CompletedProcess(argv, convergence(), b"", b"")
                if operation == "init":
                    self.assertIn("-backend=false", argv)
                    self.assertFalse((directory / "terraform-data" / "terraform.tfstate").exists())
                if operation == "apply":
                    self.assertIn("-lock=true", argv)
                    self.assertIn("-lock-timeout=0s", argv)
                    if native:
                        native()
                return subprocess.CompletedProcess(argv, 0, b'{"provider_selections":{}}', b"")

            argv = ["secure_rollout", mode, "test", STACK, "all", "all", folder, "--artifact-id", "1"]
            with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", argv), patch.multiple(
                secure_rollout, download=lambda *_: None, protect_plan=lambda *_: None,
                verify_payload=verified, command=command,
                context=lambda *_: ({"backend": BACKEND, "stack": STACK, "providers": {}}, {}, []),
                require_identity=lambda *_: self.stages.append("azure-account"),
                snapshot=state, check_terraform=lambda *_: None,
            ):
                return secure_rollout.main()

    def test_missing_or_wrong_approval_blocks_before_azure_login(self):
        self.assertEqual(self.exercise(approved=False, mode="verify"), 1)
        self.assertEqual(self.stages, [])
        for field, value in (
            ("backend", dict(BACKEND, key="unexpected")), ("apply_client_id", "wrong"),
            ("repository_id", 12), ("commit_sha", "b" * 40), ("environment", "prod-apply"),
            ("dependencies", {"network": BACKEND}), ("controls", {}),
            ("expires_at", stamp(self.now - timedelta(seconds=30))),
        ):
            with self.subTest(field=field):
                record = dict(self.approval, **{field: value})
                with self.assertRaisesRegex(ValueError, "Azure write-exclusion approval"):
                    require_apply_controls(self.manifest, json.dumps({STACK: record}), CLIENT, now=self.now)

    def test_nonproduction_risk_acceptance_is_explicit_and_never_production(self):
        dispatch = {
            "ACCEPT_NONPRODUCTION_STATE_RISK": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_RUN_ATTEMPT": "1", "GITHUB_REF": "refs/heads/main", "GITHUB_REF_PROTECTED": "true",
            "REQUESTED_SCOPE": "test", "REQUESTED_STACK": STACK, "REQUESTED_ACTION": "apply",
            "TARGET_ENVIRONMENT": "test",
        }
        self.assertEqual(require_apply_controls(self.manifest, "", CLIENT, dispatch=dispatch),
                         "nonproduction-risk-accepted")
        for field, value in (
            ("GITHUB_EVENT_NAME", "push"), ("GITHUB_RUN_ATTEMPT", "2"),
            ("GITHUB_REF", "refs/heads/feature"), ("GITHUB_REF_PROTECTED", "false"),
            ("REQUESTED_SCOPE", "all"), ("REQUESTED_STACK", "all"),
            ("REQUESTED_ACTION", "plan"), ("TARGET_ENVIRONMENT", "prod-apply"),
            ("ACCEPT_NONPRODUCTION_STATE_RISK", "false"),
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    require_apply_controls(self.manifest, "", CLIENT, dispatch=dict(dispatch, **{field: value}))
        for scope in ("prod", "tenant"):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                require_apply_controls(dict(self.manifest, scope=scope), "", CLIENT,
                                       dispatch=dict(dispatch, REQUESTED_SCOPE=scope))
        with self.assertRaises(ValueError):
            require_apply_controls(self.manifest, "{}", CLIENT, dispatch=dispatch)
        self.assertIsNone(require_apply_controls(self.manifest, json.dumps({STACK: self.approval}),
                                                CLIENT, dispatch=dispatch))
        prod = dict(self.manifest, scope="prod", backend=dict(BACKEND, key=binding("prod", STACK)[1]))
        prod_record = dict(self.approval, scope="prod", environment="prod-apply", backend=prod["backend"])
        self.assertIsNone(require_apply_controls(prod, json.dumps({STACK: prod_record}), CLIENT))

    def test_nonproduction_plan_blocks_publication_if_storage_baseline_fails(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {
            "SECURE_ROLE": "plan", "ACCEPT_NONPRODUCTION_STATE_RISK": "true",
        }, clear=True), patch.object(sys, "argv", [
            "secure_rollout", "plan", "test", STACK, "all", "all", folder,
        ]), patch.multiple(
            secure_rollout, context=lambda *_: (self.manifest, {}, []),
            require_identity=lambda *_: None, initialize=lambda *_: None,
            snapshot=lambda *_: self.manifest, verify_saved_backend=lambda *_: None,
            command=lambda *_, **__: subprocess.CompletedProcess([], 0, b"", b""),
            terraform=lambda *_, **__: subprocess.CompletedProcess([], 0, b'{"resource_changes":[]}', b""),
        ), patch.object(secure_rollout, "require_storage_baseline", side_effect=ValueError("baseline failed")) as baseline, \
                patch.object(secure_rollout, "bundle") as publish:
            self.assertEqual(secure_rollout.main(), 1)
            baseline.assert_called_once()
            publish.assert_not_called()

    def test_nonproduction_storage_baseline_requires_exact_account_and_disabled_shared_access(self):
        backend = self.manifest["backend"]
        resource_id = (f"/subscriptions/{backend['subscription_id']}/resourceGroups/{backend['resource_group_name']}"
                       f"/providers/Microsoft.Storage/storageAccounts/{backend['storage_account_name']}")
        metadata = {"id": resource_id, "sharedKey": False, "publicBlob": False}
        for change in ({}, {"id": "/wrong"}, {"sharedKey": None}, {"sharedKey": True}, {"publicBlob": True}):
            with self.subTest(change=change), patch.object(secure_rollout, "command", return_value=
                    subprocess.CompletedProcess([], 0, json.dumps(dict(metadata, **change)).encode(), b"")) as call:
                if change:
                    with self.assertRaises(ValueError):
                        secure_rollout.require_storage_baseline(self.manifest)
                else:
                    secure_rollout.require_storage_baseline(self.manifest)
                self.assertEqual(call.call_args.args[0][:4], ["az", "storage", "account", "show"])

    def test_missing_before_init_does_not_recreate_state(self):
        self.blob.failure = "missing"
        self.assertEqual(self.exercise(), 1)
        self.assertEqual(self.stages, ["azure-account", "snapshot-1"])
        self.assertEqual(self.blob.mutations, [])

    def test_unreadable_or_unavailable_during_preparation_stops_before_apply(self):
        for failure in ("unreadable", "unavailable"):
            with self.subTest(failure=failure):
                self.blob.failure = None
                def fault(number):
                    if number == 2:
                        self.blob.failure = failure
                self.assertEqual(self.exercise(prepare=fault), 1)
                self.assertEqual(self.stages[-3:], ["init", "version", "snapshot-2"])
                self.assertEqual(self.blob.mutations, [])

    def test_final_validation_detects_all_replaced_generations_and_existing_lease(self):
        for fault in ("deleted", "recreated", "same-lineage-serial", "lineage", "serial", "etag", "version", "lease"):
            with self.subTest(fault=fault):
                self.setUp()

                def change(number):
                    if number != 3:
                        return
                    if fault == "deleted":
                        self.blob.failure = "missing"
                    if fault in {"recreated", "same-lineage-serial"}:
                        self.blob.state["outputs"] = {"other": True}
                    if fault == "lineage":
                        self.blob.state["lineage"] = "00000000-0000-0000-0000-000000000099"
                    if fault == "serial":
                        self.blob.state["serial"] += 1
                    if fault in {"recreated", "etag"}:
                        self.blob.etag = "new"
                    if fault in {"recreated", "version"}:
                        self.blob.version = "new"
                    if fault == "lease":
                        self.blob.lease = True

                self.assertEqual(self.exercise(prepare=change), 1)
                self.assertEqual(self.stages[-1], "snapshot-3")
                self.assertNotIn("apply", self.stages)
                self.assertEqual(self.blob.mutations, [])

    def test_approval_expiry_at_final_read_prevents_native_apply(self):
        def expire(number):
            if number == 3:
                self.approval["expires_at"] = stamp(self.now - timedelta(seconds=1))
                os.environ["STATE_INTEGRITY_APPROVALS"] = json.dumps({STACK: self.approval})
        self.assertEqual(self.exercise(prepare=expire), 1)
        self.assertEqual(self.stages[-1], "snapshot-3")
        self.assertEqual(self.blob.mutations, [])

    def test_native_boundary_models_external_delete_and_overwrite_denial(self):
        def native():
            self.assertEqual(self.stages[-2:], ["snapshot-3", "apply"])
            for action in ("delete", "overwrite", "break"):
                self.assertFalse(self.blob.external_attempt(action))
            self.blob.mutations.extend(["native-acquire", "native-release"])
        self.assertEqual(self.exercise(native=native), 0)
        self.assertEqual(self.blob.denied, ["delete", "overwrite", "break"])
        self.assertEqual(self.blob.mutations, ["native-acquire", "native-release"])

    def test_delete_after_last_read_exposes_native_creation_boundary(self):
        def native():
            self.assertEqual(self.stages[-2:], ["snapshot-3", "apply"])
            self.blob.failure = "missing"
            self.blob.mutations.append("external-delete")
            # This model denies the native fallback. The stock backend would
            # otherwise attempt PutBlockBlob before acquiring its lease.
            raise ValueError("Simulated Azure denial of native missing-blob creation")
        self.assertEqual(self.exercise(native=native), 1)
        self.assertEqual(self.stages[-1], "apply")
        self.assertEqual(self.blob.mutations, ["external-delete"])

    def test_lease_loss_stops_without_retry_or_convergence_plan(self):
        def native():
            self.blob.mutations.append("native-acquire")
            raise ValueError("Simulated native lease loss")
        self.assertEqual(self.exercise(native=native), 1)
        self.assertEqual(self.stages[-1], "apply")
        self.assertEqual(self.stages.count("apply"), 1)
        self.assertEqual(self.blob.mutations, ["native-acquire"])

    def test_post_apply_replacement_at_same_serial_stops_convergence_plan(self):
        def native():
            self.blob.mutations.extend(["native-acquire", "native-release"])
            self.blob.state["outputs"] = {"unexpected": True}
        self.assertEqual(self.exercise(native=native), 1)
        self.assertEqual(self.stages[-2:], ["apply", "snapshot-4"])
        self.assertNotIn("plan", self.stages)

    def test_nonproduction_convergence_avoids_self_induced_lock_generation(self):
        def native():
            self.blob.state["serial"] += 1
            self.blob.etag = "apply-etag"
            self.blob.version = "apply-version"
        def convergence():
            self.assertEqual(self.stages[-2:], ["snapshot-5", "plan"])
            return 0
        self.assertEqual(self.exercise(risk=True, native=native, convergence=convergence), 0)
        self.assertEqual(self.stages[-3:], ["snapshot-5", "plan", "snapshot-6"])

    def test_strict_convergence_retains_native_lock_and_generation_guard(self):
        def lock_metadata_change():
            self.blob.etag = "lock-metadata-etag"
            self.blob.version = "lock-metadata-version"
            return 0
        self.assertEqual(self.exercise(convergence=lock_metadata_change), 1)
        self.assertEqual(self.stages[-2:], ["plan", "snapshot-5"])

    def test_nonproduction_convergence_rejects_generation_changes(self):
        for fault in ("etag", "version", "content", "lineage", "serial", "lease", "missing"):
            with self.subTest(fault=fault):
                self.blob = BlobSimulation()
                def change():
                    if fault == "content":
                        self.blob.state["outputs"] = {"changed": True}
                    elif fault == "lineage":
                        self.blob.state["lineage"] = "00000000-0000-0000-0000-000000000003"
                    elif fault == "serial":
                        self.blob.state["serial"] += 1
                    elif fault == "lease":
                        self.blob.lease = True
                    elif fault == "missing":
                        self.blob.failure = "blobnotfound"
                    else:
                        setattr(self.blob, fault, "changed")
                    return 0
                self.assertEqual(self.exercise(risk=True, convergence=change), 1)
                self.assertEqual(self.stages[-2:], ["plan", "snapshot-6"])

    def test_nonproduction_convergence_rejects_drift_and_precheck_changes(self):
        self.assertEqual(self.exercise(risk=True, convergence=lambda: 2), 1)
        def change(number):
            if number == 5:
                self.blob.etag = "unexpected"
        self.assertEqual(self.exercise(risk=True, prepare=change), 1)
        self.assertNotIn("plan", self.stages)

    def test_invalid_backend_target_fails_before_initialization(self):
        self.manifest["backend"] = dict(BACKEND, key="unbound.tfstate")
        self.assertEqual(self.exercise(), 1)
        self.assertEqual(self.stages, [])
        self.assertEqual(self.blob.mutations, [])
