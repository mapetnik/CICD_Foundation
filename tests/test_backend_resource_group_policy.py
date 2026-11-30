import json
from pathlib import Path
import unittest


class BackendResourceGroupPolicyTest(unittest.TestCase):
    def test_policy_targets_only_configured_resource_group_updates(self):
        root = Path(__file__).resolve().parents[1]
        policy = json.loads((root / "bootstrap/backend-resource-group-policy.json").read_text())
        self.assertEqual(policy["mode"], "All")
        self.assertEqual(policy["policyRule"]["then"]["effect"], "deny")
        self.assertEqual(policy["policyRule"]["if"]["allOf"], [
            {"field": "type", "equals": "Microsoft.Resources/subscriptions/resourceGroups"},
            {"field": "name", "equals": "[parameters('backendResourceGroup')]"},
        ])


if __name__ == "__main__":
    unittest.main()
