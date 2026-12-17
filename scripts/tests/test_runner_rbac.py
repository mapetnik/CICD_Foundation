import json
import unittest
from pathlib import Path


BOOTSTRAP = Path(__file__).resolve().parents[2] / "bootstrap"
VMSS = "Microsoft.Compute/virtualMachineScaleSets"
RG_DELETE = "Microsoft.Resources/subscriptions/resourceGroups/delete"
AUTHORIZATION = "Microsoft.Authorization"


class RunnerRbacTest(unittest.TestCase):
    def test_regular_operator_cannot_grant_privileges_or_remove_runner_pool(self):
        definition = json.loads((BOOTSTRAP / "azure-custom-role.json").read_text())
        actions = set(definition["Actions"])
        forbidden = {
            RG_DELETE, f"{VMSS}/delete", f"{VMSS}/delete/action",
            f"{VMSS}/virtualMachines/delete",
            *(f"{AUTHORIZATION}/{operation}" for operation in (
                "roleDefinitions/write", "roleDefinitions/delete",
                "locks/write", "locks/delete",
            )),
        }
        self.assertFalse(actions & forbidden)
        self.assertNotIn(f"{AUTHORIZATION}/roleAssignments/write", actions)
        self.assertNotIn(f"{AUTHORIZATION}/roleAssignments/delete", actions)
        self.assertEqual({action for action in actions if "*" in action}, {"*/read"})

    def test_runtime_roles_only_have_required_vmss_actions(self):
        roles = json.loads((BOOTSTRAP / "runner-runtime-roles.json").read_text())
        cleanup = {f"{VMSS}/read", f"{VMSS}/virtualMachines/read", f"{VMSS}/delete/action"}
        self.assertEqual(set(roles["Runner-Control"]), cleanup | {f"{VMSS}/write"})
        self.assertEqual(set(roles["Reaper"]), cleanup)
        self.assertEqual(set(roles["Runner-Destroy"]), {f"{VMSS}/read", f"{VMSS}/delete"})
