import json
import runpy
import subprocess
import sys
import unittest
from pathlib import Path


GUARD = Path(__file__).resolve().parents[1] / "guard-runner-plan.py"
DOMAIN_WORKFLOW = GUARD.parents[1] / ".github/workflows/domain-execute.yml"
dedicated_destroy = runpy.run_path(str(GUARD))["dedicated_destroy"]
GROUP = "/subscriptions/11111111-1111-1111-1111-111111111111/resourceGroups/rg-test-github-runners"


def resource(kind, address, identifier, actions=None):
    return {"type": kind, "address": address, "mode": "managed",
            "change": {"actions": actions or ["delete"], "before": {"id": identifier}}}


def runner_plan():
    return {"resource_changes": [
        resource("azurerm_resource_group", "azurerm_resource_group.github_runners[0]", GROUP),
        resource("azurerm_management_lock", "azurerm_management_lock.github_runners[0]",
                 GROUP + "/providers/Microsoft.Authorization/locks/runner"),
        resource("azurerm_linux_virtual_machine_scale_set",
                 "module.github_vmss_runners[0].azurerm_linux_virtual_machine_scale_set.runner",
                 GROUP + "/providers/Microsoft.Compute/virtualMachineScaleSets/runner"),
    ]}


class RunnerPlanGuardTest(unittest.TestCase):
    def test_authorized_mode_accepts_only_dedicated_deletes_with_lock(self):
        result = dedicated_destroy(runner_plan(), GROUP)
        self.assertIn(GROUP.lower(), result)
        self.assertIn((GROUP + "/providers/Microsoft.Authorization/locks/runner").lower(), result)

    def test_authorized_mode_rejects_shared_changes_and_out_of_scope_ids(self):
        for item in (
            resource("azurerm_log_analytics_workspace", "module.logging[0].azurerm_log_analytics_workspace.central",
                     GROUP + "/providers/Microsoft.OperationalInsights/workspaces/shared"),
            resource("azurerm_private_endpoint", "module.github_vmss_runners[0].azurerm_private_endpoint.storage",
                     GROUP.replace("rg-test-github-runners", "rg-network") + "/providers/Microsoft.Network/privateEndpoints/pe"),
            resource("azurerm_management_lock", "azurerm_management_lock.github_runners[0]",
                     GROUP + "/providers/Microsoft.Authorization/locks/runner", ["delete", "create"]),
        ):
            with self.subTest(item=item["address"]), self.assertRaises(ValueError):
                plan = runner_plan()
                plan["resource_changes"].append(item)
                dedicated_destroy(plan, GROUP)

    def test_authorized_mode_refuses_missing_lock_and_unrelated_drift(self):
        plan = runner_plan()
        plan["resource_changes"].pop(1)
        with self.assertRaises(ValueError):
            dedicated_destroy(plan, GROUP)
        plan = runner_plan()
        plan["resource_drift"] = [{"address": "module.logging[0].azurerm_log_analytics_workspace.central"}]
        with self.assertRaises(ValueError):
            dedicated_destroy(plan, GROUP)
    def apply_guard(self, address, actions):
        return subprocess.run(
            [sys.executable, str(GUARD)],
            input=json.dumps({
                "format_version": "1.2",
                "resource_changes": [{"address": address, "change": {"actions": actions}}],
            }),
            text=True,
            capture_output=True,
            check=False,
        )

    def test_blocks_deletion_and_replacement_of_runner_resources(self):
        for address in (
            "module.github_vmss_runners[0].azurerm_linux_virtual_machine_scale_set.runner",
            "azurerm_resource_group.github_runners[0]",
            "azurerm_management_lock.github_runners[0]",
        ):
            for actions in (["delete"], ["create", "delete"], ["delete", "create"]):
                with self.subTest(address=address, actions=actions):
                    result = self.apply_guard(address, actions)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(address, result.stderr)

    def test_allows_regular_model_update(self):
        result = self.apply_guard(
            "module.github_vmss_runners[0].azurerm_linux_virtual_machine_scale_set.runner",
            ["update"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_domain_execution_blocks_fork_prs_before_oidc(self):
        workflow = DOMAIN_WORKFLOW.read_text(encoding="utf-8")
        job = workflow.split("  terraform:\n", 1)[1]
        guard, execution = job.split("    runs-on:", 1)
        self.assertIn("github.event_name != 'pull_request_target'", guard)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", guard)
        self.assertIn("id-token: write", execution)
