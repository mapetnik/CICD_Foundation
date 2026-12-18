from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest
from unittest.mock import patch

import test_deployment_contract as fixtures
import msgpack
import yaml

ROOT = fixtures.ROOT

sys.path.insert(0, str(ROOT / "scripts"))

from plan_manifest import digest
import secure_rollout
from secure_rollout import download, terraform, validate_claims, verify_payload
from saved_plan_backend import verify_saved_backend
from state_fingerprint import dependency_keys, read_fingerprint, require_same_snapshot, snapshot
from state_writer_inventory import COORDINATED_WRITERS, LEGACY_WRITERS, require_coordinated_writers, writer_paths


class SecureRolloutTest(unittest.TestCase):
    def test_endpoint_migration_requires_reviewed_imports(self):
        legacy = {
            "address": 'module.intune.null_resource.intune_config["compliance-w11"]',
            "change": {"actions": ["delete"]},
        }
        native = {
            "address": 'module.intune.msgraph_resource.intune_config["compliance-w11"]',
            "change": {"actions": ["create"]},
        }
        with self.assertRaises(ValueError):
            secure_rollout.require_endpoint_migration_guard(
                {"resource_changes": [legacy, native]}
            )
        secure_rollout.require_endpoint_migration_guard(
            {"resource_changes": [native]}
        )
        def existing_graph(arguments):
            self.assertEqual(arguments[1:3], ["rest", "--method"])
            return subprocess.CompletedProcess(arguments, 0, json.dumps({
                "value": [{"displayName": "Compliance - Windows 11 Baseline"}]
            }).encode())
        with self.assertRaisesRegex(ValueError, "already exists"):
            secure_rollout.require_endpoint_migration_guard(
                {"resource_changes": [native]},
                {"enabled": True},
                existing_graph,
            )

    def test_aib_identity_stage_rejects_non_identity_and_destructive_changes(self):
        target = '-target=azurerm_user_assigned_identity.image_builder["first"]'
        address = target.removeprefix("-target=")
        resource = {"address": address, "mode": "managed", "change": {"actions": ["create"]}}
        secure_rollout.require_aib_identity_plan({"resource_changes": [resource]}, [target])
        for change in (["delete"], ["delete", "create"], ["update"]):
            with self.subTest(change=change), self.assertRaises(ValueError):
                secure_rollout.require_aib_identity_plan({"resource_changes": [dict(resource, change={"actions": change})]}, [target])
        with self.assertRaises(ValueError):
            secure_rollout.require_aib_identity_plan({"resource_changes": [dict(resource, address="azurerm_role_assignment.example")]}, [target])

    def setUp(self):
        fixture = fixtures.ManifestTest()
        fixture.setUp()
        self.manifest = fixture.manifest
        self.backend = self.manifest["backend"]
        self.fields = {"repository": "org/repo", "repository_id": 1, "repository_owner_id": 2,
                       "run_id": 3, "run_attempt": 1, "commit_sha": "a" * 40,
                       **{key: self.manifest[key] for key in
                          ("workflow_ref", "workflow_sha", "job_workflow_ref", "job_workflow_sha")}}

    def mock_state(self, body, *, error=None, lease="available", etag="etag"):
        def invoke(argv, **kwargs):
            self.assertIn("--auth-mode", argv)
            self.assertEqual(argv[argv.index("--auth-mode") + 1], "login")
            self.assertIn(argv[3], {"show", "download"})
            if error:
                return subprocess.CompletedProcess(argv, error, b"", b"private state")
            if argv[3] == "download":
                self.assertEqual(argv[argv.index("--if-match") + 1], etag)
                Path(argv[argv.index("--file") + 1]).write_bytes(body)
                data = {}
            else:
                data = {"versionId": "version-1", "properties": {"etag": etag, "contentLength": len(body),
                                       "lease": {"status": "unlocked", "state": lease}}}
            return subprocess.CompletedProcess(argv, 0, json.dumps(data).encode(), b"")
        return invoke

    def encoded_plan(self, **override):
        def varint(number):
            if number < 128:
                return bytes((number,))
            return bytes(((number & 127) | 128,)) + varint(number >> 7)

        def field(number, value):
            return varint(number * 8 + 2) + varint(len(value)) + value

        settings = dict(self.backend, use_oidc=True, use_azuread_auth=True, **override)
        backend = field(1, b"azurerm") + field(2, field(1, msgpack.packb(settings))) + field(3, b"default")
        plan = BytesIO()
        with ZipFile(plan, "w") as archive:
            archive.writestr("tfplan", b"\x08\x03" + field(13, backend) + field(14, b"1.9.5"))
        return plan.getvalue()

    def test_saved_backend_rejects_foreign_key_and_embedded_credentials(self):
        verify_saved_backend(BytesIO(self.encoded_plan()), self.backend)
        for override in ({"client_id": "unexpected"}, {"access_key": "unexpected"},
                         {"oidc_token": "unexpected"}, {"use_cli": True}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "invalid backend"):
                verify_saved_backend(BytesIO(self.encoded_plan(**override)), self.backend)
        with self.assertRaises(ValueError):
            verify_saved_backend(BytesIO(self.encoded_plan()), dict(self.backend, key="wrong.tfstate"))

    def test_content_digest_is_over_raw_bytes_independent_of_blob_metadata(self):
        state = {"version": 4, "outputs": {}, "resources": [], "lineage": self.manifest["state"]["lineage"], "serial": 0}
        body = json.dumps(state).encode()
        first = read_fingerprint(self.backend, invoke=self.mock_state(body))
        again = read_fingerprint(self.backend, invoke=self.mock_state(body, etag="new"))
        self.assertEqual(first["content_sha256"], again["content_sha256"])
        self.assertEqual(again["version_id"], "version-1")
        for field in ("serial", "lineage"):
            self.assertEqual(dict(first, **{field: "different"})["content_sha256"], first["content_sha256"])
        changed = json.dumps(dict(state, outputs={"example": {"value": True}})).encode()
        current = read_fingerprint(self.backend, invoke=self.mock_state(changed))
        self.assertEqual((first["lineage"], first["serial"]), (current["lineage"], current["serial"]))
        self.assertNotEqual(first["content_sha256"], current["content_sha256"])
        network = dict(self.backend, key="greenfield/network.tfstate")
        old = {"state": first, "dependencies": {"network": dict(first, backend=network)}}
        new = {"state": first, "dependencies": {"network": dict(current, backend=network)}}
        with self.assertRaisesRegex(ValueError, "State changed"):
            require_same_snapshot(old, new)

    def test_state_read_only_and_invalid_responses(self):
        valid = json.dumps({"version": 4, "outputs": {}, "resources": [],
                            "lineage": self.manifest["state"]["lineage"], "serial": 0}).encode()
        self.assertEqual(read_fingerprint(self.backend, invoke=self.mock_state(valid))["content_sha256"], digest(valid))
        for body, error, lease in (
            (valid, 3, "available"), (valid, 77, "available"),
            (b"", None, "available"), (b"invalid", None, "available"),
            (valid, None, "leased"), (valid, None, "unknown"), (b"[]", None, "available"),
        ):
            with self.subTest(body=body, error=error, lease=lease), self.assertRaises(ValueError):
                read_fingerprint(self.backend, invoke=self.mock_state(body, error=error, lease=lease))

    def test_dependencies_are_declared_by_registry(self):
        base = {"platform_ops": {"enabled": False}, "compute_vms": {}}
        self.assertFalse(dependency_keys("prod", "platform", base))
        base["platform_ops"].update(enabled=True, ai={"enabled": True, "private_endpoint_subnet_ref": "spoke.subnet"})
        self.assertFalse(dependency_keys("prod", "platform", base))
        avd = {"avd": {"hostpools": {"r": {"a": {"enabled": True, "fslogix": {"enabled": True}}}}}}
        self.assertEqual(dependency_keys("test", "avd", avd), {
            "network": "greenfield/test/network.tfstate",
            "platform": "greenfield/test/platform-ops.tfstate",
        })
        self.assertEqual(dependency_keys("prod", "services", {}), {
            "network": "greenfield/network.tfstate", "platform": "greenfield/platform-ops.tfstate",
        })

        def network_unavailable(backend):
            if backend["key"] == "greenfield/network.tfstate":
                raise ValueError("Network state unavailable")
            return self.manifest["state"]

        with self.assertRaisesRegex(ValueError, "Network state unavailable"):
            snapshot("prod", "avd", self.backend, avd, read=network_unavailable)

    def test_snapshot_rejects_serial_lineage_content_and_dependency_changes(self):
        require_same_snapshot(self.manifest, self.manifest)
        for field, value in (("serial", 1), ("lineage", "changed"), ("content_sha256", "changed")):
            for section in ("state", "network"):
                actual = deepcopy(self.manifest)
                state = actual["state"] if section == "state" else actual["dependencies"][section]
                state[field] = value
                with self.subTest(field=field, section=section), self.assertRaises(ValueError):
                    require_same_snapshot(self.manifest, actual)
        actual = dict(self.manifest, dependencies={})
        with self.assertRaises(ValueError):
            require_same_snapshot(self.manifest, actual)
        with self.assertRaises(ValueError):
            require_same_snapshot(actual, self.manifest)
        metadata = dict(self.manifest["state"], etag="lock-changed")
        require_same_snapshot(self.manifest, dict(self.manifest, state=metadata))

    def test_artifact_id_archive_and_signed_invocation(self):
        archive = BytesIO()
        with ZipFile(archive, "w") as bundle:
            bundle.writestr("payload.zip.gpg", b"encrypted")
        data = archive.getvalue()
        artifact = {"id": 4, "expired": False, "digest": f"sha256:{digest(data)}", "size_in_bytes": len(data),
                    "workflow_run": {"id": 3, "repository_id": 1, "head_repository_id": 1, "head_sha": "a" * 40}}
        run = {"id": 3, "run_attempt": 1, "head_sha": "a" * 40, "repository": {"id": 1, "owner": {"id": 2}}}
        invocation = "https://github.com/org/repo/actions/runs/3/attempts/1"
        certificate = {"sourceRepositoryIdentifier": "1", "sourceRepositoryOwnerIdentifier": "2",
                       "runInvocationURI": invocation, "buildConfigURI": f'https://github.com/{self.fields["workflow_ref"]}',
                       "buildConfigDigest": self.fields["workflow_sha"],
                       "buildSignerURI": f'https://github.com/{self.fields["job_workflow_ref"]}'}

        statement = {
            "predicateType": "https://slsa.dev/provenance/v1",
            "subject": [{"digest": {"sha256": digest(b"encrypted")}}],
            "predicate": {"runDetails": {"metadata": {"invocationId": invocation}}},
        }

        def fetch(*args):
            if args[0] == "attestation":
                self.assertEqual(args[args.index("--cert-oidc-issuer") + 1], "https://token.actions.githubusercontent.com")
                return json.dumps([{"verificationResult": {"signature": {"certificate": certificate},
                    "statement": statement,
                }}]).encode()
            if args[1].endswith("/zip"):
                return data
            return json.dumps(run if "/runs/" in args[1] else artifact).encode()

        with TemporaryDirectory() as root:
            download(self.fields, "4", Path(root), fetch=fetch)
            for target, key, altered in (
                (artifact, "id", 8), (artifact, "digest", "sha256:bad"), (artifact, "expired", True),
                (artifact["workflow_run"], "id", 8), (run, "run_attempt", 2),
                (run["repository"], "id", 8), (run, "head_sha", "b" * 40),
            ):
                with self.subTest(key=key), patch.dict(target, {key: altered}), self.assertRaises(ValueError):
                    download(self.fields, "4", Path(root), fetch=fetch)
            for invalid in ({"predicateType": "unrecognized"}, {"subject": [{"digest": {"sha256": "wrong"}}]}):
                with self.subTest(statement=invalid), patch.dict(statement, invalid), self.assertRaises(ValueError):
                    download(self.fields, "4", Path(root), fetch=fetch)
            for key in list(certificate):
                with self.subTest(claim=key), patch.dict(certificate, {key: "unexpected"}), self.assertRaises(ValueError):
                    download(self.fields, "4", Path(root), fetch=fetch)
                with self.subTest(missing=key), patch.dict(certificate, {k: v for k, v in certificate.items() if k != key},
                                                          clear=True), self.assertRaises(ValueError):
                    download(self.fields, "4", Path(root), fetch=fetch)

    def test_payload_verifies_actual_plan_and_live_context(self):
        created = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.manifest["created_at"] = created.isoformat().replace("+00:00", "Z")
        self.manifest["expires_at"] = (created + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        plan = self.encoded_plan()
        self.manifest["plan_sha256"] = digest(plan)
        keys = ("lockfile_sha256", "config_sha256", "terraform_version", "environment", "scope")
        context = {key: self.manifest[key] for key in keys}
        with TemporaryDirectory() as root:
            directory = Path(root)

            def write(payload):
                with ZipFile(directory / "payload.zip", "w") as archive:
                    archive.writestr("manifest.json", json.dumps(self.manifest))
                    archive.writestr("tfplan", payload)
                    archive.writestr("backend.json", json.dumps({
                        "version": 3, "terraform_version": "1.9.5",
                        "backend": {"type": "azurerm", "hash": 1, "config": dict(
                            self.backend, use_oidc=True, use_azuread_auth=True)},
                    }))

            write(plan)
            verify_payload(context, directory)
            for key in keys:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    verify_payload(dict(context, **{key: "changed"}), directory)
            write(b"modified plan")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                verify_payload(context, directory)

    def test_test_hosted_image_update_requires_explicit_authorized_dispatch(self):
        manifest = dict(self.manifest, scope="test", stack="network",
                        runner_image="ubuntu26@20261129.15.1", runner_platform="linux_amd64")
        fields = dict(manifest, runner_image="ubuntu26@20261214.36.1")
        dispatch = {
            "ACCEPT_TEST_RUNNER_IMAGE_UPDATE": "true", "EXECUTION_RUNNER_ENVIRONMENT": "github-hosted",
            "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_REF": "refs/heads/main", "GITHUB_REF_PROTECTED": "true",
            "REQUESTED_SCOPE": "test", "REQUESTED_STACK": "network", "REQUESTED_ACTION": "apply",
            "TARGET_ENVIRONMENT": "test", "SECURE_ROLE": "apply",
        }
        secure_rollout.verify_execution_context(manifest, fields, dispatch)
        for key in dispatch:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "runner_image"):
                secure_rollout.verify_execution_context(manifest, fields, dict(dispatch, **{key: ""}))
        for changes in ({"scope": "prod"}, {"scope": "tenant"}, {"stack": "avd"}, {"stack": "w365"},
                        {"runner_platform": "linux_arm64"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                secure_rollout.verify_execution_context(dict(manifest, **changes), dict(fields, **changes), dispatch)
        for image in ("ubuntu24@20261214.36.1", "ubuntu26@20261101.1.1", "private@20261214.36.1"):
            with self.subTest(image=image), self.assertRaises(ValueError):
                secure_rollout.verify_execution_context(manifest, dict(fields, runner_image=image), dispatch)
        with self.assertRaisesRegex(ValueError, "config_sha256, runner_image"):
            secure_rollout.verify_execution_context(manifest, dict(fields, config_sha256="changed"), dispatch)

    def test_claims_reject_wrong_role_or_context(self):
        fields = self.manifest
        subject = "example:job_workflow_ref:approved"
        keys = ("repository", "workflow_ref", "workflow_sha", "job_workflow_ref", "job_workflow_sha")
        claims = {key: fields[key] for key in keys}
        claims.update(iss="https://token.actions.githubusercontent.com", aud="api://AzureADTokenExchange",
                      sub=subject, environment="prod-plan", sha=fields["commit_sha"],
                      **{key: str(fields[key]) for key in ("repository_id", "repository_owner_id", "run_id", "run_attempt")})
        validate_claims(claims, fields, "plan", subject)
        immutable = f'repo:org@{fields["repository_owner_id"]}/repo@{fields["repository_id"]}:environment:prod-plan'
        validate_claims(dict(claims, sub=immutable), fields, "plan", immutable)
        with self.assertRaises(ValueError):
            validate_claims(dict(claims, sub=immutable, job_workflow_ref="other"), fields, "plan", immutable)
        for key in claims:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_claims(dict(claims, **{key: "changed"}), fields, "plan", subject)
        with self.assertRaises(ValueError):
            validate_claims(claims, fields, "apply", subject)

    def test_terraform_rejects_credential_and_command_overrides(self):
        for variable in ("ARM_CLIENT_SECRET", "ARM_ACCESS_KEY", "TF_CLI_ARGS_apply", "TF_VAR_config_path"):
            with self.subTest(variable=variable), patch.dict(os.environ, {variable: "override"}, clear=True):
                with self.assertRaisesRegex(ValueError, "override"):
                    terraform({"stack": "avd"}, ["apply", "plan"])
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "runtime credentials"):
                terraform({"stack": "avd"}, ["apply", "plan"])
        env = {"SECURE_ROLE": "plan", "ARM_CLIENT_ID": "plan-client", "EXPECTED_ROLE_CLIENT_ID": "plan-client",
               "ARM_TENANT_ID": "tenant", "ACTIONS_ID_TOKEN_REQUEST_URL": "url", "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "token"}
        with patch.dict(os.environ, env, clear=True), patch.object(secure_rollout, "check_terraform"), patch.object(secure_rollout, "command"):
            terraform({"stack": "avd"}, ["plan", "-input=false", "-lock=false"])
            with self.assertRaisesRegex(ValueError, "PLAN identity"):
                terraform({"stack": "avd"}, ["plan", "-input=false", "-lock=true"])

    def test_repository_writers_match_inventory_and_reject_unknowns(self):
        self.assertTrue((LEGACY_WRITERS.keys() | COORDINATED_WRITERS) <= writer_paths(ROOT))
        require_coordinated_writers(ROOT)
        with TemporaryDirectory() as empty, patch(
            "state_writer_inventory.writer_paths", return_value={"scripts/unknown.sh"},
        ):
            with self.assertRaises(ValueError):
                require_coordinated_writers(Path(empty))

    def test_coordination_schedule_model(self):
        # Model the declared exclusive cohort. GitHub scheduling is a separate live test.
        from threading import Lock

        for holder, contender in (("network", "network"), ("network", "plan"), ("network", "apply")):
            with self.subTest(holder=holder, contender=contender):
                cohort = Lock()
                with cohort:
                    self.assertFalse(cohort.acquire(blocking=False))
                self.assertTrue(cohort.acquire(blocking=False))
                cohort.release()
        cohort = Lock()
        own = Lock()
        with cohort, own:
            expected = deepcopy(self.manifest)
        with cohort:
            current = deepcopy(expected)
            current["dependencies"]["network"]["content_sha256"] = "e" * 64
        # Approval can wait while the writer completes. A resumed apply revalidates.
        with cohort, own, self.assertRaisesRegex(ValueError, "State changed"):
            require_same_snapshot(expected, current)
        with self.assertRaises(RuntimeError):
            with cohort, own:
                raise RuntimeError("job interrupted")
        self.assertTrue(cohort.acquire(blocking=False))
        cohort.release()

    def test_azure_client_id_must_match_the_fixed_role(self):
        tenant = "00000000-0000-0000-0000-000000000001"
        account = {"user": {"type": "servicePrincipal", "name": "other-client"},
                   "tenantId": tenant, "environmentName": "AzureCloud"}
        with patch.dict(os.environ, {"ARM_CLIENT_ID": "other-client", "ARM_TENANT_ID": tenant,
                                     "EXPECTED_ROLE_CLIENT_ID": "approved-client"}, clear=True), patch.object(
            secure_rollout, "command", return_value=subprocess.CompletedProcess([], 0, json.dumps(account).encode()),
        ):
            with self.assertRaisesRegex(ValueError, "identity"):
                secure_rollout.require_identity({"global": {"tenant_id": tenant}})

    def test_plan_uses_read_only_flags_and_rejects_concurrent_change(self):
        changing = deepcopy(self.manifest)
        changing["dependencies"]["network"]["serial"] += 1
        with TemporaryDirectory() as directory, patch.object(sys, "argv", [
            "secure_rollout", "plan", "prod", "avd", "all", "all", directory,
        ]), patch.dict(os.environ, {"SECURE_ROLE": "plan"}), patch.object(
            secure_rollout, "context", return_value=(self.manifest, {}, []),
        ), patch.object(secure_rollout, "require_identity"), patch.object(
            secure_rollout, "initialize",
        ) as initialize, patch.object(secure_rollout, "terraform") as run, patch.object(secure_rollout, "command"), patch.object(
            secure_rollout, "snapshot", side_effect=[self.manifest, self.manifest, changing],
        ) as read, patch.object(secure_rollout, "verify_saved_backend"), patch.object(secure_rollout, "bundle") as publish:
            self.assertEqual(secure_rollout.main(), 1)
            initialize.assert_called_once()
            self.assertEqual(run.call_args.args[1][:3], ["plan", "-input=false", "-lock=false"])
            self.assertEqual(read.call_count, 3)
            publish.assert_not_called()

    def test_workflows_use_same_lock_order_and_verify_before_login(self):
        workflows = {}
        for role in ("plan", "apply"):
            path = ROOT / ".github" / "workflows" / f"terraform-{role}.yml"
            workflows[role] = yaml.safe_load(path.read_text(encoding="ascii"))
        plan, apply = (workflows[role] for role in ("plan", "apply"))
        self.assertEqual(plan["concurrency"]["group"], "state-writers-${{ inputs.scope }}")
        self.assertEqual(apply["concurrency"]["group"], plan["concurrency"]["group"])
        for workflow in (plan, apply):
            job = workflow["jobs"]["execute"]
            self.assertNotIn("concurrency", job)
            self.assertIs(workflow["concurrency"]["cancel-in-progress"], False)
            self.assertIn("github.run_attempt == 1", job["if"])
        steps = apply["jobs"]["execute"]["steps"]
        verify = next(i for i, step in enumerate(steps) if '"$SCOPE" verify' in step.get("run", ""))
        auth = next(i for i, step in enumerate(steps) if step.get("uses") == "./.github/actions/login-environment")
        self.assertLess(verify, auth)
        self.assertEqual(apply["jobs"]["execute"]["environment"], "${{ inputs.github_environment }}")
        self.assertTrue(apply[True]["workflow_call"]["inputs"]["github_environment"]["required"])

    def test_apply_stops_before_init_when_state_changes(self):
        fields = dict(self.fields, stack="avd", scope="prod", backend=self.backend)
        changed = deepcopy(self.manifest)
        changed["state"]["content_sha256"] = "d" * 64
        with TemporaryDirectory() as directory, patch.object(sys, "argv", [
            "secure_rollout", "apply", "prod", "avd", "all", "all", directory, "--artifact-id", "4",
        ]), patch.dict(os.environ, {"SECURE_ROLE": "apply"}), patch.object(
            secure_rollout, "context", return_value=(fields, {}, []),
        ), patch.object(secure_rollout, "download"), patch.object(
            secure_rollout, "protect_plan"
        ), patch.object(
            secure_rollout, "command",
        ), patch.object(secure_rollout, "verify_payload", return_value=self.manifest), patch.object(secure_rollout, "require_apply_controls"), patch.object(
            secure_rollout, "require_identity",
        ), patch.object(secure_rollout, "snapshot", return_value=changed), patch.object(
            secure_rollout, "initialize",
        ) as initialize, patch.object(secure_rollout, "terraform") as run:
            self.assertEqual(secure_rollout.main(), 1)
            initialize.assert_not_called()
            run.assert_not_called()

    def test_apply_requires_native_lease_and_does_not_retry_lock_failure(self):
        fields = dict(self.fields, stack="avd", scope="prod", backend=self.backend)
        with TemporaryDirectory() as directory, patch.object(sys, "argv", [
            "secure_rollout", "apply", "prod", "avd", "all", "all", directory, "--artifact-id", "4",
        ]), patch.dict(os.environ, {"SECURE_ROLE": "apply"}), patch.object(
            secure_rollout, "context", return_value=(fields, {}, []),
        ), patch.object(secure_rollout, "download"), patch.object(
            secure_rollout, "protect_plan"
        ), patch.object(
            secure_rollout, "command",
        ), patch.object(secure_rollout, "verify_payload", return_value=self.manifest), patch.object(secure_rollout, "require_apply_controls"), patch.object(
            secure_rollout, "require_identity",
        ), patch.object(secure_rollout, "snapshot", return_value=self.manifest), patch.object(
            secure_rollout, "initialize",
        ), patch.object(secure_rollout, "terraform", side_effect=ValueError("Backend lease unavailable")) as run:
            self.assertEqual(secure_rollout.main(), 1)
            self.assertEqual([call.args[1][0] for call in run.call_args_list], ["apply"])
            self.assertIn("-lock=true", run.call_args.args[1])
            self.assertIn("-lock=true", run.call_args.args[1])

    def test_apply_does_not_continue_when_lease_release_is_uncertain(self):
        fields = dict(self.fields, stack="avd", scope="prod", backend=self.backend)
        with TemporaryDirectory() as directory, patch.object(sys, "argv", [
            "secure_rollout", "apply", "prod", "avd", "all", "all", directory, "--artifact-id", "4",
        ]), patch.dict(os.environ, {"SECURE_ROLE": "apply"}), patch.object(
            secure_rollout, "context", return_value=(fields, {}, []),
        ), patch.object(secure_rollout, "download"), patch.object(
            secure_rollout, "protect_plan"
        ), patch.object(
            secure_rollout, "command",
        ), patch.object(secure_rollout, "verify_payload", return_value=self.manifest), patch.object(secure_rollout, "require_apply_controls"), patch.object(
            secure_rollout, "require_identity",
        ), patch.object(secure_rollout, "snapshot", side_effect=[
            self.manifest, self.manifest, self.manifest, ValueError("State blob lease is active or indeterminate"),
        ]), patch.object(secure_rollout, "initialize"), patch.object(secure_rollout, "terraform") as run:
            self.assertEqual(secure_rollout.main(), 1)
            self.assertEqual([call.args[1][0] for call in run.call_args_list], ["apply"])

    def test_real_terraform_rejects_stale_and_foreign_saved_plan(self):
        executable = os.environ.get("SECURE_ROLLOUT_TEST_TERRAFORM")
        if not executable:
            self.skipTest("Set SECURE_ROLLOUT_TEST_TERRAFORM to the Terraform 1.9.5 binary")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = {key: value for key, value in os.environ.items() if not key.startswith(("TF_", "ARM_"))}
            env["CHECKPOINT_DISABLE"] = "1"
            (root / "main.tf").write_text('resource "terraform_data" "fixture" { input = "offline" }', encoding="ascii")
            state = {"version": 4, "terraform_version": "1.9.5", "serial": 1,
                     "lineage": "00000000-0000-0000-0000-000000000001", "outputs": {}, "resources": []}

            def terraform_local(*args):
                return subprocess.run([executable, *args], cwd=root, env=env, capture_output=True, text=True)

            self.assertEqual(json.loads(terraform_local("version", "-json").stdout)["terraform_version"], "1.9.5")
            init = terraform_local("init", "-backend=false", "-input=false", "-no-color")
            self.assertEqual(init.returncode, 0, init.stderr)
            target = root / "terraform.tfstate"
            target.write_text(json.dumps(state), encoding="ascii")
            plan = terraform_local("plan", "-input=false", "-out=fixture.plan", "-no-color")
            self.assertEqual(plan.returncode, 0, plan.stderr)
            for mutation, expected in (
                ({"serial": 2}, "Saved plan is stale"),
                ({"lineage": "00000000-0000-0000-0000-000000000002"}, "Saved plan does not match"),
            ):
                with self.subTest(mutation=mutation):
                    modified = json.dumps(dict(state, **mutation))
                    target.write_text(modified, encoding="ascii")
                    result = terraform_local("apply", "-input=false", "-no-color", "fixture.plan")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(expected, result.stderr)
                    self.assertEqual(target.read_text(encoding="ascii"), modified)
