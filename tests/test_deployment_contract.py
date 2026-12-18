from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from deployment_contract import (
    STACKS,
    STATIC_VERSIONS,
    binding,
    check_terraform,
    check_versions,
    environment_registry,
    routine_pim_enabled,
    static_versions,
    sync_versions,
)
from plan_manifest import strict_json, validate_manifest


class DeploymentContractTest(unittest.TestCase):
    def test_deployment_workflow_uses_registry_waves_and_domain_matrices(self):
        workflow = yaml.safe_load(
            (ROOT / ".github/workflows/deploy.yml").read_text(encoding="ascii")
        )
        jobs = workflow["jobs"]
        expected = {
            "foundation-plan", "foundation-apply", "tenant-plan-2", "tenant-apply-2",
            "azure-plan-2", "azure-apply-2",
        }
        self.assertTrue(expected.issubset(jobs))
        for name in expected:
            self.assertIn("matrix", jobs[name]["strategy"])
            self.assertNotIn("${{", jobs[name]["name"])
            self.assertEqual(jobs[name]["with"]["stack"], "${{ fromJSON(needs.preflight.outputs.requests)[matrix.request].domain }}")
            self.assertEqual(jobs[name]["with"]["runner_target"],
                             "${{ toJSON(fromJSON(needs.preflight.outputs.requests)[matrix.request].runner_target) }}")
        for operation in ("plan", "apply"):
            child = yaml.safe_load(
                (ROOT / f".github/workflows/terraform-{operation}.yml").read_text(encoding="ascii")
            )
            self.assertEqual(set(child["jobs"]), {"execute"})
            self.assertIn("${{ inputs.scope }} / ${{ inputs.stack }}", child["jobs"]["execute"]["name"])
            self.assertEqual(child["jobs"]["execute"]["runs-on"], "${{ fromJSON(inputs.runner_target) }}")
            self.assertTrue(child[True]["workflow_call"]["inputs"]["runner_target"]["required"])
        drift = yaml.safe_load((ROOT / ".github/workflows/drift-detection.yml").read_text(encoding="ascii"))
        self.assertIn("runner_target", drift["jobs"]["drift"]["with"])
        self.assertFalse(any(name.startswith("plan-identity") for name in jobs))
        summary = jobs["summary"]
        self.assertTrue(summary["if"].endswith("always()"))
        self.assertIn("GITHUB_STEP_SUMMARY", summary["steps"][0]["run"])

    def test_dispatcher_resolves_compact_routes_and_limits_runner_update(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/deploy.yml").read_text(encoding="ascii"))
        script = next(step["run"] for step in workflow["jobs"]["preflight"]["steps"] if step.get("id") == "request")
        for scope, stack, action, accept, blocked in (
            ("test", "network", "apply", "true", False),
            ("test", "network", "plan", "false", False),
            ("test", "all", "initialize-state", "false", False),
            ("prod", "network", "apply", "true", True),
            ("test", "all", "apply", "true", True),
            ("test", "network", "plan", "true", True),
        ):
            with self.subTest(scope=scope, stack=stack, action=action, accept=accept), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "outputs"
                env = dict(os.environ, EVENT="workflow_dispatch", BASE="", SCOPE=scope, STACK=stack,
                           PROFILE="configured", ACTION=action, REF_PROTECTED="true",
                           ACCEPT_NONPRODUCTION_STATE_RISK="false", ACCEPT_TEST_RUNNER_IMAGE_UPDATE=accept,
                           REGION="all", GITHUB_REF="refs/heads/main", GITHUB_RUN_ATTEMPT="1",
                           GITHUB_OUTPUT=str(output))
                run = subprocess.run(["bash", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                lines = [line.split("=", 1) for line in output.read_text().splitlines()]
                values = dict(lines)
                self.assertEqual(len(lines), len(values))
                self.assertEqual(bool(values["blocked_reason"]), blocked)
                requests = json.loads(values["requests"])
                if blocked or action == "initialize-state":
                    self.assertEqual(requests, {})
                else:
                    self.assertEqual(json.loads(values["foundation"]), ["test/network"])
                    self.assertEqual(requests["test/network"]["runner_target"], "ubuntu-latest")

    def test_preparation_summary_distinguishes_authorization_handoff(self):
        workflow = yaml.safe_load(
            (ROOT / ".github/workflows/deploy.yml").read_text(encoding="ascii")
        )
        script = workflow["jobs"]["summary"]["steps"][0]["run"]
        # Exercise the actual summary shell with a read-only mocked job response.
        script = "gh() { echo '{\"jobs\":[{\"name\":\"Skipped\",\"started_at\":null,\"completed_at\":null,\"conclusion\":\"skipped\"}]}'; }\n" + script
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"
            for scope, status, result, expected, success in (
                ("test", "authorization-required", "success", "authorization-required", True),
                ("test", "verified", "success", "success", True),
                ("test", "", "success", "failed", False),
                ("test", "authorization-required", "failure", "failed", False),
                ("prod", "authorization-required", "success", "failed", False),
            ):
                with self.subTest(scope=scope, status=status, result=result):
                    summary.write_text("", encoding="ascii")
                    env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), GITHUB_SHA="a" * 40,
                               GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY="example/repo",
                               GITHUB_RUN_ID="1", OPERATION="provision-resource-groups", SCOPE=scope,
                               DOMAINS="[]", PROFILE="configured", REGION="all", COMPONENT="all",
                               BLOCKED_REASON="", PREPARATION_STATUS=status,
                               NEEDS=json.dumps({"preflight": {"result": "success"},
                                                 "preparation": {"result": result}}))
                    run = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
                    self.assertEqual(run.returncode == 0, success, run.stderr)
                    self.assertIn(f"| Overall | **{expected}** |", summary.read_text(encoding="ascii"))

    def test_routine_workflows_block_privileged_resources(self):
        self.assertFalse(routine_pim_enabled("tenant", "identity"))
        self.assertFalse(routine_pim_enabled("tenant", "security"))
        self.assertFalse(routine_pim_enabled("test", "platform"))
        for name in ("terraform-plan.yml", "terraform-apply.yml"):
            workflow = (ROOT / ".github/workflows" / name).read_text(encoding="ascii")
            self.assertIn("routine-pim-enabled", workflow)
            self.assertIn("separately authorized privileged path", workflow)

    def test_bootstrap_provisioning_uses_public_control_plane_runner(self):
        import yaml

        workflow = yaml.safe_load((ROOT / ".github/workflows/terraform-provision.yml").read_text(encoding="utf-8"))
        self.assertEqual(set(workflow["jobs"]), {"preparation"})
        self.assertEqual(workflow["jobs"]["preparation"]["runs-on"], "ubuntu-latest")

    def test_security_profiles_cannot_be_downgraded(self):
        import yaml

        document = yaml.safe_load((ROOT / "scopes/registry.yml").read_text(encoding="ascii"))
        self.assertEqual(document["scopes"]["test"]["security_profile"], "nonproduction")
        self.assertTrue(document["scopes"]["test"]["allow_self_review"])
        self.assertEqual(document["scopes"]["prod"]["security_profile"], "production")
        self.assertFalse(document["scopes"]["prod"]["allow_self_review"])
        document["scopes"]["prod"]["security_profile"] = "nonproduction"
        with tempfile.NamedTemporaryFile("w", suffix=".yml", encoding="ascii", delete=False) as stream:
            yaml.safe_dump(document, stream)
            path = Path(stream.name)
        try:
            with self.assertRaisesRegex(ValueError, "production security profile"):
                environment_registry(path)
        finally:
            path.unlink()

    def test_registered_environment_binding_and_disabled_scope(self):
        registry = environment_registry()
        registry["scopes"]["sandbox"] = dict(registry["scopes"]["test"], state_prefix="greenfield/sandbox")
        registry["bindings"]["sandbox"] = {"network": "greenfield/sandbox/network.tfstate"}
        with patch("deployment_contract.environment_registry", return_value=registry):
            self.assertEqual(binding("sandbox", "network"), ("sandbox", "greenfield/sandbox/network.tfstate"))
            registry["scopes"]["sandbox"]["enabled"] = False
            with self.assertRaises(ValueError):
                binding("sandbox", "network")

    def test_all_bindings_and_root_backend_keys(self):
        roots = ROOT / "stacks"
        self.assertEqual({path.name for path in roots.iterdir() if path.is_dir()}, set(STACKS))
        expected = {
            ("tenant", "identity"): ("prod", "00-tenant-identity-sec.tfstate"),
            ("tenant", "security"): ("prod", "security.tfstate"),
            ("tenant", "endpoint"): ("prod", "01-tenant-intune-mgmt.tfstate"),
        }
        for stack, key in {
            "network": "network", "platform": "platform-ops", "services": "services",
            "avd": "avd", "w365": "w365",
        }.items():
            expected["prod", stack] = ("prod", f"greenfield/{key}.tfstate")
            expected["test", stack] = ("test", f"greenfield/test/{key}.tfstate")
        for scope in ("tenant", "test", "prod", "unknown"):
            for stack in (*STACKS, "unknown"):
                if (scope, stack) in expected:
                    self.assertEqual(binding(scope, stack), expected[scope, stack])
                else:
                    with self.assertRaises(ValueError):
                        binding(scope, stack)
        for stack in STACKS:
            config = "\n".join(path.read_text(encoding="ascii") for path in (roots / stack).glob("*.tf"))
            keys = re.findall(r'backend "azurerm"\s*\{[^}]*\bkey\s*=\s*"([^"]+)"', config)
            self.assertEqual(keys, [expected["tenant" if stack in STACKS[:3] else "prod", stack][1]])

    def test_version_guard(self):
        with patch.object(subprocess, "check_output", return_value=b'{"terraform_version":"1.9.5"}'):
            self.assertEqual(check_terraform("terraform")["terraform_version"], "1.9.5")
        with patch.object(subprocess, "check_output", return_value=b'{"terraform_version":"1.9.6"}'):
            with self.assertRaisesRegex(ValueError, "1.9.5"):
                check_terraform("terraform")

    def test_static_version_declarations_match_central_catalog(self):
        import yaml

        check_versions(ROOT)
        with (ROOT / "scopes/global.yaml").open(encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
        document["tenant"]["technical"]["provider_constraints"]["hashicorp/azurerm"] = "~> 9.0"
        with patch("deployment_contract.load_config", return_value=document):
            with self.assertRaisesRegex(ValueError, "provider constraint"):
                check_versions(ROOT)

    def test_api_version_drift_is_detected(self):
        import yaml

        document = yaml.safe_load((ROOT / "scopes/global.yaml").read_text(encoding="utf-8"))
        document["tenant"]["technical"]["github_api"] = "2000-01-01"
        with patch("deployment_contract.load_config", return_value=document):
            with self.assertRaisesRegex(ValueError, "github_api version"):
                check_versions(ROOT)

    def test_static_versions_sync_all_consumers_and_are_idempotent(self):
        import yaml

        technical = yaml.safe_load((ROOT / "scopes/global.yaml").read_text(encoding="utf-8"))["tenant"]["technical"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in {entry[0] for entry in STATIC_VERSIONS}:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            for section, key in {(entry[2], entry[3]) for entry in STATIC_VERSIONS}:
                catalog = technical[section] if section else technical
                value = catalog[key]
                catalog[key] = "v1.0" if value == "beta" else "beta" if value == "v1.0" else (
                    "2030-01-01" if "-" in value else "9.9.9")
            static_versions(root, technical, sync=True)
            static_versions(root, technical)
            before = {name: (root / name).read_bytes() for name in {entry[0] for entry in STATIC_VERSIONS}}
            static_versions(root, technical, sync=True)
            self.assertEqual(before, {name: (root / name).read_bytes() for name in before})

    def test_version_sync_updates_literals_without_touching_lockfiles(self):
        import yaml

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("scopes", "stacks/example", "modules", ".github/workflows", "scripts", "modules/services/github-runners/runtime"):
                (root / name).mkdir(parents=True, exist_ok=True)
            catalog = yaml.safe_load((ROOT / "scopes/global.yaml").read_text(encoding="utf-8"))
            (root / "scopes/global.yaml").write_text(yaml.safe_dump(catalog), encoding="utf-8")
            tf = root / "stacks/example/main.tf"
            tf.write_text('terraform {\n  required_providers {\n    azurerm = {\n      source = "hashicorp/azurerm"\n      version = "~> 3.0"\n    }\n  }\n}\n', encoding="utf-8")
            lock = root / "stacks/example/.terraform.lock.hcl"
            lock.write_text('provider "registry.terraform.io/hashicorp/azurerm" { version = "4.81.0" }\n', encoding="utf-8")
            workflow = root / ".github/workflows/test.yml"
            workflow.write_text('env:\n  TF_VERSION: "1.8.0"\n', encoding="utf-8")
            (root / "scripts/ci-requirements.txt").write_text("", encoding="utf-8")
            (root / "modules/services/github-runners/runtime/requirements.txt").write_text("", encoding="utf-8")
            before = lock.read_bytes()
            sync_versions(root)
            self.assertIn('version = "~> 4.0"', tf.read_text(encoding="utf-8"))
            self.assertIn('TF_VERSION: "1.9.5"', workflow.read_text(encoding="utf-8"))
            self.assertEqual(lock.read_bytes(), before)
            catalog["tenant"]["technical"]["terraform_cli"] = "1.9.6"
            (root / "scopes/global.yaml").write_text(yaml.safe_dump(catalog), encoding="utf-8")
            before = workflow.read_bytes()
            with self.assertRaisesRegex(ValueError, "saved-plan compatibility"):
                sync_versions(root)
            self.assertEqual(workflow.read_bytes(), before)

    def test_provider_lockfiles_cover_existing_selections(self):
        import hcl2

        expected = {
            STACKS[0]: {"hashicorp/azuread": "3.10.0"},
            STACKS[1]: {"hashicorp/azuread": "3.10.0", "microsoft/msgraph": "0.6.0"},
            STACKS[2]: {"hashicorp/azuread": "3.10.0", "microsoft/msgraph": "0.6.0"},
            STACKS[3]: {"hashicorp/azurerm": "4.81.0"},
            STACKS[4]: {"hashicorp/azurerm": "4.81.0"},
            STACKS[5]: {"hashicorp/azurerm": "4.81.0"},
            STACKS[6]: {"hashicorp/azuread": "3.10.0", "hashicorp/azurerm": "4.81.0", "hashicorp/random": "3.9.1"},
            STACKS[7]: {"hashicorp/azuread": "3.10.0", "hashicorp/azurerm": "4.81.0", "microsoft/msgraph": "0.6.0"},
        }
        for stack, versions in expected.items():
            with self.subTest(stack=stack):
                with (ROOT / "stacks" / stack / ".terraform.lock.hcl").open(encoding="ascii") as lockfile:
                    providers = hcl2.load(lockfile)["provider"]
                actual = {}
                for block in providers:
                    for address, selection in block.items():
                        actual[address.removeprefix("registry.terraform.io/")] = selection["version"]
                        self.assertGreaterEqual(sum(h.startswith("h1:") for h in selection["hashes"]), 2)
                        self.assertTrue(any(h.startswith("zh:") for h in selection["hashes"]))
                self.assertEqual(actual, versions)


class ManifestTest(unittest.TestCase):
    now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)

    def setUp(self):
        backend = {
            "subscription_id": "00000000-0000-0000-0000-000000000001",
            "storage_account_name": "examplestate", "resource_group_name": "rg-state",
            "container_name": "state", "key": "greenfield/avd.tfstate",
        }
        state = {"backend": backend, "lineage": "00000000-0000-0000-0000-000000000002",
                 "serial": 0, "content_sha256": "a" * 64, "captured_at": "2026-01-01T11:59:00Z"}
        self.manifest = {
            "schema_version": 1, "repository_id": 1, "repository_owner_id": 2,
            "run_id": 3, "run_attempt": 1, "repository": "org/repo",
            "workflow_ref": "org/repo/.github/workflows/deploy.yml@refs/heads/main",
            "job_workflow_ref": "org/repo/.github/workflows/terraform-plan.yml@refs/heads/main",
            "workflow_sha": "a" * 40, "job_workflow_sha": "b" * 40, "commit_sha": "a" * 40,
            "scope": "prod", "stack": "avd", "environment": "prod-plan",
            "terraform_version": "1.9.5", "runner_platform": "linux_amd64",
            "runner_image": "private-linux", "region": "all", "component": "all", "backend": backend,
            "providers": {"registry.terraform.io/hashicorp/azurerm": "4.81.0"},
            "lockfile_sha256": "a" * 64, "config_sha256": "b" * 64, "plan_sha256": "c" * 64,
            "state": state, "dependencies": {
                "network": dict(state, backend=dict(backend, key="greenfield/network.tfstate")),
                "platform": dict(state, backend=dict(backend, key="greenfield/platform-ops.tfstate")),
            },
            "created_at": "2026-01-01T12:00:00Z", "expires_at": "2026-01-01T13:00:00Z",
        }

    def test_valid_manifest(self):
        self.assertEqual(validate_manifest(self.manifest, now=self.now), self.manifest)

    def test_invalid_context_and_lifetime(self):
        for key, replacement in {
            "schema_version": True, "scope": "test", "environment": "prod-apply",
            "run_attempt": 2, "terraform_version": "1.9.6", "plan_sha256": "",
            "expires_at": "2026-01-01T12:00:00Z", "providers": {},
        }.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_manifest(dict(self.manifest, **{key: replacement}), now=self.now)

    def test_invalid_fingerprints_and_unknown_fields(self):
        invalid = deepcopy(self.manifest)
        invalid["dependencies"]["network"]["backend"]["key"] = "greenfield/test/network.tfstate"
        with self.assertRaises(ValueError):
            validate_manifest(invalid, now=self.now)
        invalid = deepcopy(self.manifest)
        invalid["state"]["state_bytes"] = "unexpected"
        with self.assertRaises(ValueError):
            validate_manifest(invalid, now=self.now)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            strict_json('{"state":{"serial":0,"serial":1}}')
