import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from backend_policy_assignment import ensure

SUB = "11111111-1111-1111-1111-111111111111"
TEMPLATE = ROOT / "bootstrap" / "backend-resource-group-policy.json"


class BackendPolicyAssignmentTest(unittest.TestCase):
    def test_create_reuse_and_reject_ineffective_or_conflicting_policy(self):
        base = f"/subscriptions/{SUB}/providers/Microsoft.Authorization"
        definition_id = f"{base}/policyDefinitions/cicd-state-backend-rg-deny"
        assignment_id = f"{base}/policyAssignments/cicd-state-backend-rg-deny"
        store, writes = {}, []
        exemptions = []
        def call(method, url, body=None):
            path = url.split("?", 1)[0].removeprefix("https://management.azure.com")
            if method == "put":
                writes.append(path)
                store[path.lower()] = {"id": path, **copy.deepcopy(body)}
                return store[path.lower()]
            if path.endswith("/policyDefinitions"):
                return {"value": [value for key, value in store.items() if "/policydefinitions/" in key]}
            if path.endswith("/policyAssignments"):
                return {"value": [value for key, value in store.items() if "/policyassignments/" in key]}
            if path.endswith("/policyExemptions"):
                return {"value": exemptions}
            return copy.deepcopy(store[path.lower()])
        result = ensure(SUB, "rg-state", TEMPLATE, call=call)
        self.assertEqual(result["status"], "POLICY_CONFIGURATION_VERIFIED")
        self.assertEqual(len(writes), 2)
        ensure(SUB, "rg-state", TEMPLATE, call=call)
        self.assertEqual(len(writes), 2)
        store[assignment_id.lower()]["properties"]["enforcementMode"] = "DoNotEnforce"
        with self.assertRaisesRegex(ValueError, "assignment"):
            ensure(SUB, "rg-state", TEMPLATE, call=call)
        store[assignment_id.lower()]["properties"]["enforcementMode"] = "Default"
        store[assignment_id.lower()]["properties"]["parameters"]["backendResourceGroup"]["value"] = "other"
        with self.assertRaisesRegex(ValueError, "assignment"):
            ensure(SUB, "rg-state", TEMPLATE, call=call)
        store[assignment_id.lower()]["properties"]["parameters"]["backendResourceGroup"]["value"] = "rg-state"
        exemptions.append({"properties": {"policyAssignmentId": assignment_id}})
        with self.assertRaisesRegex(ValueError, "exemption"):
            ensure(SUB, "rg-state", TEMPLATE, call=call)
        self.assertIn(definition_id.lower(), store)


if __name__ == "__main__": unittest.main()
