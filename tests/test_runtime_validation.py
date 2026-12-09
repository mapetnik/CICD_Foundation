import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import secure_rollout
from plan_manifest import digest
from runtime_validation_fixture import FIXTURE, validate_fixture
from saved_plan_backend import verify_backend_metadata
from state_fingerprint import read_fingerprint, require_same_snapshot


TARGET = validate_fixture(FIXTURE)
BACKEND = {
    **{name: TARGET[name] for name in ("storage_account_name", "container_name", "key")},
    "resource_group_name": "rg-disposable-fixture", "subscription_id": "00000000-0000-0000-0000-000000000001",
}
STATE = b'{"version":4,"serial":10,"lineage":"00000000-0000-0000-0000-000000000002","resources":[],"outputs":{}}'


def metadata(**overrides):
    return json.dumps({"version": 3, "terraform_version": "1.9.5", "backend": {
        "type": "azurerm", "hash": 1,
        "config": dict(BACKEND, use_oidc=True, use_azuread_auth=True) | overrides,
    }}).encode()


def fingerprint(*, outcome=None, etag="first", version="v1", body=STATE, outputs=None):
    def invoke(args, **kwargs):
        operation = args[3]
        assert args[args.index("--name") + 1] == BACKEND["key"]
        assert args[:3] == ["az", "storage", "blob"] and operation in {"show", "download"}
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if outcome in {"deleted", "forbidden", "unreachable"}:
            return subprocess.CompletedProcess(args, 1, b"", outcome.encode())
        if operation == "download":
            assert args[args.index("--if-match") + 1] == etag
            Path(args[args.index("--file") + 1]).write_bytes(body)
            return subprocess.CompletedProcess(args, 0, b"{}", b"")
        response = {"versionId": version, "properties": {
            "etag": etag, "contentLength": len(body),
            "lease": {"status": "locked" if outcome == "lease" else "unlocked", "state": "available"},
        }}
        return subprocess.CompletedProcess(args, 0, json.dumps(response).encode(), b"")

    return read_fingerprint(BACKEND, invoke=invoke, outputs=outputs)


class RuntimeValidationTest(unittest.TestCase):
    def test_requested_outputs_are_explicit_and_non_sensitive(self):
        state = json.loads(STATE)
        state["outputs"] = {"wanted": {"sensitive": False, "value": {"id": "ok"}},
                            "secret": {"sensitive": True, "value": "do not expose"}}
        body = json.dumps(state).encode()
        fp, values = fingerprint(body=body, outputs=["wanted"])
        self.assertEqual(values, {"wanted": {"id": "ok"}})
        self.assertEqual(fp["content_sha256"], digest(body))
        for requested in (["secret"], ["missing"]):
            with self.assertRaises(ValueError) as error:
                fingerprint(body=body, outputs=requested)
            self.assertNotIn("do not expose", str(error.exception))

    def test_aib_network_resolution_validates_scope_and_ids(self):
        from state_fingerprint import aib_networks
        sub = BACKEND["subscription_id"]
        vnet = f"/subscriptions/{sub}/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/build"
        config = {"global": {"subscription_id": sub, "location": "westeurope", "state_backend": {
            key: BACKEND[key] for key in ("resource_group_name", "storage_account_name", "container_name")}},
            "image_definitions": {"image": {"image_builder": {"enabled": True, "subnet_ref": "spokes.westeurope.build.builder"}}}}
        entries = {"spokes.westeurope.build": {"virtual_network_id": vnet, "subnet_ids": {"builder": vnet + "/subnets/builder"}}}
        def read(backend, *, outputs):
            self.assertEqual(backend["key"], "greenfield/test/network.tfstate")
            return {}, {"networks": entries, "external_runner_spokes": {}}
        self.assertEqual(aib_networks("test", config, read=read)["image"]["subnet_id"], vnet + "/subnets/builder")
        entries["spokes.westeurope.build"]["subnet_ids"]["builder"] = vnet + "/other/builder"
        with self.assertRaises(ValueError):
            aib_networks("test", config, read=read)

    def test_fixture_rejects_unknown_keys_credentials_and_live_mode(self):
        script = ROOT / "scripts/runtime_validation_fixture.py"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "unsafe.json"
            for overrides in ({"key": "elsewhere.tfstate"}, {"token": "fake"},
                              {"mode": "live"}, {"repository": "unexpected.invalid/repo"}):
                with self.subTest(overrides=overrides):
                    path.write_text(json.dumps(dict(TARGET, **overrides)), encoding="ascii")
                    with self.assertRaises(ValueError):
                        validate_fixture(path)
            result = subprocess.run([sys.executable, str(script), "--mode", "live"],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Live execution is disabled", result.stderr)

    def test_blob_generation_contract(self):
        expected = {"state": fingerprint(), "dependencies": {}}
        require_same_snapshot(expected, {"state": fingerprint(), "dependencies": {}}, generation=True)
        for kwargs in ({"etag": "second"}, {"version": "v2"},
                       {"body": STATE.replace(b'"outputs":{}', b'"outputs": {"changed": true}')},
                       {"outcome": "deleted"}, {"outcome": "forbidden"},
                       {"outcome": "unreachable"}, {"outcome": "lease"}, {"outcome": "timeout"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                require_same_snapshot(expected, {"state": fingerprint(**kwargs), "dependencies": {}}, generation=True)

    def test_apply_init_installs_verified_metadata_only_after_backend_free_init(self):
        with TemporaryDirectory() as directory:
            parent = Path(directory)
            (parent / "backend.json").write_bytes(metadata())
            data = parent / "terraform-data"
            fields = dict(backend=BACKEND, providers={}, _apply=True, _data_dir=data)
            calls = []

            def terraform(_, args):
                calls.append(args)
                if args[0] == "init":
                    self.assertFalse((data / "terraform.tfstate").exists())
                    self.assertIn("-backend=false", args)
                    self.assertFalse(any(arg.startswith("-backend-config") for arg in args))
                return subprocess.CompletedProcess(args, 0, b'{"provider_selections":{}}', b"")

            with patch.object(secure_rollout, "terraform", side_effect=terraform):
                secure_rollout.initialize(fields)
            self.assertEqual((data / "terraform.tfstate").read_bytes(), metadata())
            self.assertEqual([args[0] for args in calls], ["init", "version"])

    def test_real_terraform_backend_free_init_needs_no_blob_or_credentials(self):
        executable = os.environ.get("SECURE_ROLLOUT_TEST_TERRAFORM")
        if not executable:
            self.skipTest("Terraform 1.9.5 binary is required for this fixture")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.tf").write_text('terraform {\n backend "azurerm" {}\n}\n', encoding="ascii")
            (root / "terraform.rc").write_text("", encoding="ascii")
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(("ARM_", "AZURE_", "TF_", "ACTIONS_", "GITHUB_"))}
            env.update(CHECKPOINT_DISABLE="1", TF_DATA_DIR=str(root / "fresh"),
                       TF_CLI_CONFIG_FILE=str(root / "terraform.rc"))
            run = subprocess.run([executable, "init", "-backend=false", "-input=false"], env=env,
                                 cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse((root / "fresh" / "terraform.tfstate").exists())

            (root / "main.tf").write_text(
                'terraform {\n backend "local" { path = "only-local.tfstate" }\n}\n', encoding="ascii",
            )
            run = subprocess.run([executable, "init", "-input=false", "-reconfigure"], env=env,
                                 cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            cached = json.loads((root / "fresh" / "terraform.tfstate").read_bytes())
            self.assertEqual(cached["version"], 3)
            self.assertEqual(cached["terraform_version"], "1.9.5")
            self.assertEqual(set(cached["backend"]), {"type", "config", "hash"})
            self.assertEqual(cached["backend"]["config"]["path"], "only-local.tfstate")
            self.assertFalse((root / "only-local.tfstate").exists())

    def test_local_metadata_rejects_backend_and_credential_overrides(self):
        verify_backend_metadata(metadata(), BACKEND)
        for changed in ({"key": "unexpected"}, {"container_name": "unexpected"}, {"access_key": "mock"},
                        {"client_id": "other"}, {"sas_token": "mock"}, {"use_oidc": False},
                        {"use_azuread_auth": False}, {"subscription_id": "unexpected"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                verify_backend_metadata(metadata(**changed), BACKEND)

    def test_apply_aborts_after_approval_without_init_or_native_apply(self):
        manifest = {"state": fingerprint(), "dependencies": {"network": fingerprint()}}
        unchanged = manifest
        moved = {"state": manifest["state"], "dependencies": {"network": fingerprint(version="changed")}}
        replaced = {"state": fingerprint(etag="other"), "dependencies": manifest["dependencies"]}
        for sequence, initialized in (([ValueError("deleted during approval")], False),
                                      ([replaced], False), ([moved], False),
                                      ([unchanged, replaced], True),
                                      ([unchanged, unchanged, moved], True)):
            with self.subTest(sequence=sequence), TemporaryDirectory() as folder:
                argv = ["runtime", "apply", "test", "avd", "all", "all", folder, "--artifact-id", "1"]
                with patch.object(sys, "argv", argv), patch.dict(os.environ, SECURE_ROLE="apply"), patch.multiple(
                    secure_rollout,
                    context=Mock(return_value=({"backend": BACKEND}, {}, [])),
                    require_identity=Mock(), download=Mock(), protect_plan=Mock(), command=Mock(),
                    verify_payload=Mock(return_value=manifest), require_apply_controls=Mock(),
                    snapshot=Mock(side_effect=sequence), initialize=Mock(), terraform=Mock(),
                ):
                    self.assertEqual(secure_rollout.main(), 1)
                    self.assertEqual(secure_rollout.initialize.called, initialized)
                    secure_rollout.terraform.assert_not_called()

    def test_pre_login_attestation_failure_does_not_request_azure_identity(self):
        with TemporaryDirectory() as folder:
            argv = ["runtime", "verify", "test", "avd", "all", "all", folder, "--artifact-id", "1"]
            with patch.object(sys, "argv", argv), patch.dict(os.environ, SECURE_ROLE="apply"), patch.multiple(
                secure_rollout, context=Mock(return_value=({"backend": BACKEND}, {}, [])),
                download=Mock(side_effect=ValueError("Unexpected attestation schema")),
                check_job_claims=Mock(), require_identity=Mock(), terraform=Mock(),
            ):
                self.assertEqual(secure_rollout.main(), 1)
                secure_rollout.check_job_claims.assert_not_called()
                secure_rollout.require_identity.assert_not_called()
                secure_rollout.terraform.assert_not_called()

    def test_distinct_oidc_clients_are_required_before_token_request(self):
        good = "00000000-0000-0000-0000-000000000001"
        for other in (good, "invalid", ""):
            with self.subTest(other=other), patch.dict(os.environ, {
                "SECURE_ROLE": "plan", "EXPECTED_ROLE_CLIENT_ID": good, "EXPECTED_OTHER_ROLE_CLIENT_ID": other,
            }, clear=True), patch.object(secure_rollout, "urlopen") as token:
                with self.assertRaisesRegex(ValueError, "distinct configured identities"):
                    secure_rollout.check_job_claims({})
                token.assert_not_called()

    def test_runtime_rejects_wrong_missing_and_fallback_credentials(self):
        clean = {"ARM_CLIENT_ID": "mock-plan", "EXPECTED_ROLE_CLIENT_ID": "mock-plan",
                 "ARM_TENANT_ID": "fixture", "ACTIONS_ID_TOKEN_REQUEST_URL": "https://fixture.invalid",
                 "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "mock-token"}
        for mutation in ({"ARM_CLIENT_ID": "mock-apply"}, {"ARM_CLIENT_ID": ""},
                         {"ACTIONS_ID_TOKEN_REQUEST_TOKEN": ""}, {"ACTIONS_ID_TOKEN_REQUEST_URL": ""},
                         {"ARM_USE_OIDC": "false"}, {"ARM_USE_CLI": "true"}, {"ARM_CLIENT_SECRET": "mock"},
                         {"ARM_ACCESS_KEY": "mock"}, {"ARM_USE_MSI": "true"}, {"TF_DATA_DIR": "external"}):
            with self.subTest(mutation=mutation), patch.dict(os.environ, dict(clean, **mutation), clear=True), patch.object(
                secure_rollout, "command",
            ) as invoke, self.assertRaises(ValueError):
                secure_rollout.terraform({"stack": "avd"}, ["plan", "-lock=true"])
                invoke.assert_not_called()


    def test_plan_role_refuses_writers_and_lease_enabled_plan(self):
        env = {
            "SECURE_ROLE": "plan", "ARM_CLIENT_ID": "mock-plan", "EXPECTED_ROLE_CLIENT_ID": "mock-plan",
            "ARM_TENANT_ID": "fixture", "ACTIONS_ID_TOKEN_REQUEST_URL": "https://fixture.invalid",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "mock-token",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(secure_rollout, "command") as invoke:
            for args in (["apply", "tfplan"], ["state", "push"], ["force-unlock", "id"],
                         ["plan"], ["plan", "-lock=true", "-lock=false"]):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, "PLAN identity"):
                    secure_rollout.terraform({"stack": "avd"}, args)
            invoke.assert_not_called()

    def test_provider_permission_denied_does_not_publish_a_plan(self):
        stable = {"state": fingerprint(), "dependencies": {}}
        with TemporaryDirectory() as folder:
            argv = ["runtime", "plan", "tenant", "identity", "all", "all", folder]
            with patch.object(sys, "argv", argv), patch.dict(os.environ, SECURE_ROLE="plan"), patch.multiple(
                secure_rollout,
                context=Mock(return_value=({"backend": BACKEND}, {}, [])),
                require_identity=Mock(), snapshot=Mock(return_value=stable), initialize=Mock(),
                terraform=Mock(side_effect=ValueError("Mock provider refused Graph read (403)")), bundle=Mock(),
            ):
                self.assertEqual(secure_rollout.main(), 1)
                secure_rollout.terraform.assert_called_once()
                secure_rollout.bundle.assert_not_called()

    def test_cohort_scope_and_replay_model(self):
        import yaml
        groups = {}
        for role in ("plan", "apply"):
            workflow = yaml.safe_load((ROOT / f".github/workflows/terraform-{role}.yml").read_bytes())
            groups[role] = workflow["concurrency"]["group"].split("||")[0]
            self.assertIn("github.run_attempt == 1", workflow["jobs"]["execute"]["if"])
            self.assertFalse(workflow["concurrency"]["cancel-in-progress"])
        self.assertEqual(groups["plan"], groups["apply"])
        self.assertIn("inputs.scope", groups["plan"])
        self.assertIn("state-writers-", groups["plan"])

        # This model represents the declared exclusion, not GitHub queue behavior.
        running = set()
        def schedule(scope_key, attempt):
            if attempt != 1 or scope_key in running:
                return False
            running.add(scope_key)
            return True

        for competitor in ("plan", "apply", "network-writer"):
            with self.subTest(competitor=competitor):
                self.assertTrue(schedule("fixture-a", 1))
                self.assertFalse(schedule("fixture-a", 1))
                self.assertTrue(schedule("fixture-b", 1))
                running.clear()  # Interrupted job releases modeled scheduling.
                self.assertFalse(schedule("fixture-a", 2))
                self.assertTrue(schedule("fixture-a", 1))
                running.clear()


if __name__ == "__main__":
    unittest.main()
