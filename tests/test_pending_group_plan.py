import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pending_group_plan import validate


class PendingGroupPlanTest(unittest.TestCase):
    def test_exact_creations_only(self):
        address = 'azurerm_resource_group.network["westeurope"]'
        change = {"address": address, "mode": "managed", "type": "azurerm_resource_group",
                  "change": {"actions": ["create"], "before": None, "after": {"name": "rg-workload"}}}
        expected = {address: "rg-workload"}
        self.assertTrue(validate({"resource_changes": [change]}, expected))
        for actions in (["delete"], ["delete", "create"], ["update"]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                validate({"resource_changes": [{**change, "change": {**change["change"], "actions": actions}}]}, expected)
        extra = {"address": "azurerm_storage_account.backend", "mode": "managed", "type": "azurerm_storage_account",
                 "change": {"actions": ["update"]}}
        with self.assertRaises(ValueError):
            validate({"resource_changes": [change, extra]}, expected)


if __name__ == "__main__":
    unittest.main()
