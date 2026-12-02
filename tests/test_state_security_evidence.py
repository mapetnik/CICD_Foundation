"""Synthetic evidence tests. These do not query or attest Azure."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import state_security_evidence as security

PLAN = "00000000-0000-0000-0000-000000000001"
APPLY = "00000000-0000-0000-0000-000000000002"
GROUP = "00000000-0000-0000-0000-000000000003"
ADMIN = "00000000-0000-0000-0000-000000000004"
ROLE = "00000000-0000-0000-0000-000000000005"
WRITER = "00000000-0000-0000-0000-000000000006"
NETWORK = "test/02-network"
DEPENDENT = "test/04-avd"
STAMP = "2026-11-26T00:00:00Z"


def permissions(*, data=(), management=(), exclude=()):
    return [{"actions": list(management), "notActions": [], "dataActions": list(data),
             "notDataActions": list(exclude)}]


class EvidenceAssessmentTest(unittest.TestCase):
    def setUp(self):
        self.data = security.inventory()
        for target in self.data["targets"]:
            target["backend"].update(subscription_id=PLAN, resource_group_name="rg-synthetic",
                                     storage_account_name="syntheticoffline", container_name="mock-only")
        self.target = next(target for target in self.data["targets"] if target["id"] == NETWORK)
        self.scope = security.target_scopes(self.target)["container"]
        self.export = security.empty_export()
        self.export.update(source_id="synthetic_fixture", collected_at=STAMP)
        self.export["coverage"] = dict.fromkeys(self.export["coverage"], True)
        self.record = {
            "backend": self.target["backend"], "management_groups": [], "indirect_principals": {},
            "identities": {"PLAN": PLAN, "APPLY": APPLY},
            "external_paths": dict.fromkeys(security.EXTERNAL_FIELDS, False),
        }
        self.export["targets"][NETWORK] = self.record
        self.export["role_definitions"] = {
            ROLE: {"name": "Custom fixture role", "permissions": permissions(data=[f"{security.BLOB}/read"])},
            WRITER: {"name": "Synthetic writer", "permissions": permissions(data=[f"{security.BLOB}/write"])},
        }

    def assignment(self, principal=PLAN, role=ROLE, scope=None, kind="ServicePrincipal", conditional=False):
        self.export["assignments"].append({
            "principal_id": principal, "principal_type": kind, "role_id": role,
            "scope": scope or self.scope, "conditional": conditional,
        })

    def network(self):
        security.validate_export(self.export)
        result = security.assess(self.data, self.export, STAMP)
        return next(target for target in result["targets"] if target["id"] == NETWORK)

    def principal(self, identifier=PLAN):
        return next(row for row in self.network()["principals"] if row["object_id"] == identifier)

    def test_canonical_inventory_has_ten_bindings(self):
        inventory = security.inventory()
        self.assertEqual(len(inventory["targets"]), 10)
        for target in inventory["targets"]:
            self.assertEqual(target["backend"]["key"], security.binding(target["scope"], target["stack"])[1])
            self.assertNotIn("__", str(target["backend"]))
        self.assertEqual(security.assess(inventory, security.empty_export(), STAMP)["status"], "BLOCKED")

    def test_test_only_inventory_and_incomplete_evidence_remain_blocked(self):
        inventory = security.inventory(scopes=("test",))
        self.assertEqual(len(inventory["targets"]), 4)
        self.assertTrue(all(target["scope"] == "test" for target in inventory["targets"]))
        assessment = security.assess(inventory, security.empty_export(), STAMP)
        self.assertEqual(assessment["status"], "BLOCKED")
        self.assertEqual(len(assessment["targets"]), 4)

    def test_direct_assignment_uses_custom_actions(self):
        self.assignment()
        operation = self.principal()["operations"]["read_blob"]
        self.assertEqual(operation["result"], "ALLOWED")
        self.assertEqual(operation["confidence"], "INFERRED")
        self.assertEqual(operation["assignments"][0]["inheritance"], "DIRECT")
        self.assertEqual(operation["assignments"][0]["role_id"], ROLE)

    def test_inherited_assignment_includes_management_group(self):
        management_group = "/providers/Microsoft.Management/managementGroups/mock"
        self.record["management_groups"] = [management_group]
        self.assignment(scope=management_group)
        self.assertEqual(self.principal()["operations"]["read_blob"]["assignments"][0]["inheritance"], "INHERITED")

    def test_nested_group_assignment_resolves_principal(self):
        self.export["groups"][GROUP] = {"complete": True, "members": {ADMIN: "Group"}}
        self.export["groups"][ADMIN] = {"complete": True, "members": {PLAN: "ServicePrincipal"}}
        self.assignment(GROUP, kind="Group")
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "ALLOWED")

    def test_wildcard_data_actions_and_not_data_actions(self):
        self.export["role_definitions"][ROLE]["permissions"] = permissions(
            data=[f"{security.BLOB}/*"], exclude=[f"{security.BLOB}/delete*"],
        )
        self.assignment()
        row = self.principal()
        self.assertEqual(row["operations"]["lease_break"]["result"], "ALLOWED")
        self.assertEqual(row["operations"]["delete_blob"]["rbac"], "DENIED")
        self.assertIn("PLAN_PERMISSION_BOUNDARY", row["blockers"])

    def test_deny_assignment_takes_precedence(self):
        self.assignment()
        self.export["deny_assignments"].append({
            "principal_id": PLAN, "principal_type": "ServicePrincipal", "scope": self.scope,
            "permissions": permissions(data=[f"{security.BLOB}/read"]),
            "exclude_ids": [], "do_not_apply_to_children": False,
        })
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "DENIED")

    def test_conditional_assignment_is_unknown(self):
        self.assignment(conditional=True)
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "UNKNOWN")

    def test_shared_key_sas_and_public_access_are_blockers(self):
        for access, operation in (("shared_key", "overwrite_blob"), ("service_sas", "overwrite_blob"),
                                  ("user_delegation_sas", "overwrite_blob"), ("public_container", "read_blob")):
            with self.subTest(access=access):
                self.record["external_paths"][access] = True
                self.assertIn(f"EXTERNAL_PATH_{access.upper()}", self.network()["unresolved"])
                self.assertEqual(self.principal()["operations"][operation]["result"], "UNKNOWN")
                self.record["external_paths"][access] = False

    def test_external_admin_and_apply_admin_are_flagged(self):
        self.export["role_definitions"][ROLE]["permissions"] = permissions(management=["Microsoft.Storage/*"])
        self.assignment(ADMIN)
        self.assignment(APPLY)
        self.record["indirect_principals"][GROUP] = {"principal_type": "Group", "paths": ["PIM_ELIGIBLE"]}
        self.assertIn("INDIRECT_ACCESS_PATH", self.principal(GROUP)["blockers"])
        self.assertIn("EXTERNAL_WRITER_OR_ADMIN", self.principal(ADMIN)["blockers"])
        self.assertIn("APPLY_PERMISSION_BOUNDARY", self.principal(APPLY)["blockers"])

    def test_unknown_group_membership_and_scope_fail_closed(self):
        self.assignment(GROUP, kind="Group")
        self.assertIn("GROUP_MEMBERSHIP", self.network()["unresolved"])
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "UNKNOWN")
        self.export["assignments"].clear()
        self.assignment(scope="UNKNOWN")
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "UNKNOWN")

    def test_dependency_assessment_includes_consumer_identity(self):
        dependent = next(target for target in self.data["targets"] if target["id"] == DEPENDENT)
        dependent["dependencies"].append({"id": NETWORK, "key": self.target["backend"]["key"]})
        self.export["targets"][DEPENDENT] = dict(deepcopy(self.record), backend=dependent["backend"],
                                                  identities={"PLAN": ADMIN})
        self.assignment(ADMIN)
        self.assertIn("DEPENDENCY_PLAN", self.principal(ADMIN)["responsibilities"])
        self.assertEqual(self.principal(ADMIN)["operations"]["read_blob"]["result"], "ALLOWED")

    def test_recovery_and_apply_must_be_separate(self):
        other = next(target for target in self.data["targets"] if target["id"] == DEPENDENT)
        self.export["targets"][DEPENDENT] = dict(deepcopy(self.record), backend=other["backend"],
                                                  identities={"RECOVERY": APPLY})
        self.assignment(APPLY, WRITER)
        self.assertIn("IDENTITIES_NOT_SEPARATE", self.principal(APPLY)["blockers"])

    def test_incomplete_visibility_is_never_effective_denial(self):
        self.export["coverage"]["ancestry"] = False
        self.assertEqual(self.principal()["operations"]["read_blob"]["result"], "UNKNOWN")

    def test_export_with_secret_or_wrong_target_is_rejected_or_blocked(self):
        bad = dict(self.export, access_token="mock")
        with self.assertRaises(ValueError):
            security.validate_export(bad)
        self.record["backend"] = dict(self.record["backend"], key="unexpected")
        self.assertIn("EXACT_TARGET_EXPORT", self.network()["unresolved"])


if __name__ == "__main__":
    unittest.main()
