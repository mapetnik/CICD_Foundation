import json
import os
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from zipfile import ZipFile

import yaml


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = runpy.run_path(str(ROOT / "scripts/runner-initialize.py"))


class RunnerInitializeTest(unittest.TestCase):
    def test_archive_is_reproducible_and_excludes_local_files(self):
        with TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            source.mkdir()
            for name in ("function_app.py", "requirements.txt", "host.json", "test_cache.py", ".env"):
                (source / name).write_bytes(b"fixture\r\n")
            (source / "__pycache__").mkdir()
            (source / "__pycache__/host.pyc").write_bytes(b"cache")
            one, two = Path(temp) / "one.zip", Path(temp) / "two.zip"
            digest = SCRIPT["package"](source, one)
            (source / "function_app.py").write_bytes(b"fixture\n")
            self.assertEqual(digest, SCRIPT["package"](source, two))
            with ZipFile(one) as archive:
                self.assertEqual(archive.namelist(), ["function_app.py", "host.json", "requirements.txt"])
                self.assertTrue(all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in archive.infolist()))

    def test_order_and_fail_closed(self):
        names = "plan verify_plan build apply grant publish verify open_pool".split()
        for stop in (None, "verify_plan", "grant", "publish", "verify"):
            with self.subTest(stop=stop):
                history = []
                steps = {name: Mock(side_effect=lambda *_, name=name: history.append(name)) for name in names}
                if stop:
                    def fail():
                        history.append(stop)
                        raise ValueError("Blocked")
                    steps[stop].side_effect = lambda *_: fail()
                    with self.assertRaises(ValueError):
                        SCRIPT["initialize"](**steps)
                    self.assertEqual(history, names[:names.index(stop) + 1])
                else:
                    SCRIPT["initialize"](**steps)
                    self.assertEqual(history, names)

    def test_initialize_workflow_and_readiness_gate(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/runner-admin.yml").read_text(encoding="utf-8"))
        job = workflow["jobs"]["initialize"]
        self.assertIn("runner-initialize", job["environment"])
        self.assertIn("github.ref_protected", job["if"])
        self.assertIn("require-runner-approval.sh", job["steps"][1]["run"])
        self.assertIn("exit 2", job["steps"][2]["run"])
        self.assertEqual(job["steps"][3]["with"]["client-id"], "${{ vars.RUNNER_INITIALIZE_CLIENT_ID }}")
        shell = (ROOT / "scripts/runner-initialize.sh").read_text(encoding="utf-8")
        commands = ("require-runner-approval.sh", "verify-live-readiness.sh",
                    "enabled == true", "terraform -chdir", "python scripts/runner-initialize.py")
        offsets = [shell.index(command) for command in commands]
        self.assertEqual(offsets, sorted(offsets))
        gate = (ROOT / "scripts/require-runner-approval.sh").read_text(encoding="utf-8")
        self.assertIn("prevent_self_review == true", gate)
        self.assertIn('.state == "approved"', gate)
        self.assertIn('.name == $target', gate)

    def test_shell_blocks_before_terraform_when_approval_or_readiness_fails(self):
        command = """
            gh() { return 99; }
            jq() { echo greenfield/test/platform-ops.tfstate; }
            yq() { return 99; }
            az() { return 99; }
            python() { [[ "$1" == scripts/deployment_contract.py ]] && echo '{"key":"greenfield/test/platform-ops.tfstate"}' || return 99; }
            terraform() { echo terraform; return 99; }
            bash() {
                printf '%s\n' "$1"
                [[ "$1" != "$BLOCK_STEP" ]]
            }
            source scripts/runner-initialize.sh
        """
        for blocked, expected in (
            ("require-runner-approval", ["require-runner-approval"]),
            ("verify-live-readiness", ["require-runner-approval", "validate-domain-config", "verify-live-readiness"]),
        ):
            with self.subTest(blocked=blocked):
                run = subprocess.run(
                    [os.environ.get("BASH", "bash"), "-c", command], cwd=ROOT,
                    env={**os.environ, "RUNNER_SCOPE": "test", "RUNNER_INSTANCE": "we/runner-01", "BLOCK_STEP": f"scripts/{blocked}.sh"},
                    text=True, capture_output=True, check=False,
                )
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertEqual(run.stdout.splitlines(), [f"scripts/{name}.sh" for name in expected])

    def test_provisioning_role_keeps_destructive_and_rbac_writes_out(self):
        definition = json.loads((ROOT / "bootstrap/runner-bootstrap-role.json").read_text(encoding="utf-8"))
        actions = [action.lower() for action in definition["Actions"]]
        self.assertIn("microsoft.authorization/locks/write", actions)
        self.assertFalse(any("/delete" in action or "/roleassignments/write" in action
                             or "/roledefinitions/write" in action for action in actions))

    def test_complete_plan_requires_private_pool_and_rejects_shared_mutation(self):
        group = "rg-test-github-runners"
        changes = []
        def create(kind, address, **after):
            changes.append({"type": kind, "address": address, "mode": "managed",
                            "change": {"after": after, "actions": ["create"]}})

        for kind in SCRIPT["guard"]["ROOT_RUNNER_TYPES"]:
            create(kind, f"{kind}.github_runners[0]", name=group, lock_level="CanNotDelete")
        for kind in ("azurerm_linux_virtual_machine_scale_set", "azurerm_storage_account",
                     "azurerm_resource_group_template_deployment"):
            create(kind, f"module.github_vmss_runners[0].{kind}.runner", instances=0,
                   public_network_access_enabled=False, shared_access_key_enabled=False)
        kind = "azurerm_function_app_flex_consumption"
        for role in sorted(SCRIPT["APP_ROLES"]):
            create(kind, f'module.github_vmss_runners[0].{kind}.runner["{role}"]',
                   public_network_access_enabled=role == "ingress",
                   storage_authentication_type="SystemAssignedIdentity",
                   webdeploy_publish_basic_authentication_enabled=False)
            changes[-1]["index"] = role
        plan = {"format_version": "1.2", "resource_changes": changes}
        SCRIPT["validate_plan"](plan, group)
        create("azurerm_log_analytics_workspace", "module.logging[0].azurerm_log_analytics_workspace.shared")
        with self.assertRaisesRegex(ValueError, "Unexpected initialization change"):
            SCRIPT["validate_plan"](plan, group)
        changes.pop()
        changes.pop()
        with self.assertRaisesRegex(ValueError, "Incomplete dedicated runner graph"):
            SCRIPT["validate_plan"](plan, group)
