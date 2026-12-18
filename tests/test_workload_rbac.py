import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from assign_workload_rbac import reconcile, migrate_legacy_operator
from deployment_contract import operator_role_name

SUB = "11111111-1111-1111-1111-111111111111"
PLAN = "22222222-2222-2222-2222-222222222222"
APPLY = "33333333-3333-3333-3333-333333333333"
ROLE = "44444444-4444-4444-4444-444444444444"
TEMPLATE = ROOT / "bootstrap" / "azure-custom-role.json"


class WorkloadRbacTest(unittest.TestCase):
    def test_legacy_migration_requires_approval_and_exact_assignment(self):
        expected = json.loads(TEMPLATE.read_text())
        target = f"/subscriptions/{SUB}"
        legacy = {"name": ROLE, "scope": target, "principalId": APPLY,
                  "principalType": "ServicePrincipal", "roleDefinitionId": "/roles/" + ROLE,
                  "condition": None, "conditionVersion": None}
        scoped = dict(legacy, scope=target + "/resourceGroups/workload")
        rows = [legacy, scoped]
        deletes = []
        def invoke(args, data=None):
            if args[:3] == ["role", "definition", "list"]:
                return [{"name": ROLE, "roleName": operator_role_name("test"), "roleType": "CustomRole",
                         "assignableScopes": [target], "permissions": [{k[0].lower() + k[1:]: expected[k]
                         for k in ("Actions", "NotActions", "DataActions", "NotDataActions")}]}]
            if args[:3] == ["role", "assignment", "list"]:
                return rows
            if args[:3] == ["role", "assignment", "delete"]:
                self.assertEqual(args, ["role", "assignment", "delete", "--subscription", SUB,
                                        "--ids", f"{target}/providers/Microsoft.Authorization/roleAssignments/{ROLE}"])
                deletes.append(args)
                rows.remove(legacy)
                return None
            raise AssertionError(args)
        with self.assertRaisesRegex(ValueError, "approval"):
            migrate_legacy_operator(SUB, "test", APPLY, TEMPLATE, invoke)
        legacy["principalId"] = PLAN
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            migrate_legacy_operator(SUB, "test", APPLY, TEMPLATE, invoke, approved=True)
        legacy["principalId"] = APPLY
        with self.assertRaisesRegex(ValueError, "nonproduction"):
            migrate_legacy_operator(SUB, "prod", APPLY, TEMPLATE, invoke, approved=True)
        self.assertEqual(deletes, [])
        migrate_legacy_operator(SUB, "test", APPLY, TEMPLATE, invoke, approved=True)
        migrate_legacy_operator(SUB, "test", APPLY, TEMPLATE, invoke, approved=True)
        self.assertEqual(len(deletes), 1)
        self.assertEqual(rows, [scoped])

    def test_existing_pending_idempotence_and_backend_rejection(self):
        scope = f"/subscriptions/{SUB}/resourceGroups/rg-workload"
        pending = f"/subscriptions/{SUB}/resourceGroups/rg-pending"
        groups = [{"name": "rg-workload", "scope": scope}, {"name": "rg-pending", "scope": pending}]
        assignments = []
        calls = []
        expected = json.loads(TEMPLATE.read_text())
        def invoke(args, data=None):
            calls.append(args)
            if args[:2] == ["group", "exists"]:
                return args[-1] == "rg-workload"
            if args[:3] == ["role", "definition", "list"]:
                self.assertEqual(args[args.index("--name") + 1], operator_role_name("test"))
                return [{"name": ROLE, "roleName": operator_role_name("test"), "roleType": "CustomRole",
                         "assignableScopes": [f"/subscriptions/{SUB}"], "permissions": [{k[0].lower() + k[1:]: expected[k]
                    for k in ("Actions", "NotActions", "DataActions", "NotDataActions")}]}]
            if args[:3] == ["role", "assignment", "list"]:
                return assignments
            if args[:3] == ["role", "assignment", "create"]:
                value = lambda key: args[args.index(key) + 1]
                assignments.append({"scope": value("--scope"), "principalId": value("--assignee-object-id"),
                                    "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/" + value("--role")})
                return {}
            raise AssertionError(args)
        report = reconcile(SUB, "rg-state", groups, PLAN, APPLY, TEMPLATE, invoke, scope="test")
        self.assertEqual(report, {"assigned": [scope], "pending": [pending]})
        self.assertEqual(len(assignments), 2)
        reconcile(SUB, "rg-state", groups, PLAN, APPLY, TEMPLATE, invoke, scope="test")
        self.assertEqual(len(assignments), 2)
        before = len(calls)
        with self.assertRaisesRegex(ValueError, "backend"):
            reconcile(SUB, "RG-WORKLOAD", groups, PLAN, APPLY, TEMPLATE, invoke, scope="test")
        self.assertEqual(len(calls), before)
        with self.assertRaisesRegex(ValueError, "scope"):
            reconcile(SUB, "rg-state", [{"name": "rg-workload", "scope": f"/subscriptions/{SUB}"}], PLAN, APPLY, TEMPLATE, invoke, scope="test")


if __name__ == "__main__":
    unittest.main()
