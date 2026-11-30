import json
from pathlib import Path
import unittest


class StateWriterRoleTests(unittest.TestCase):
    def test_role_has_native_write_without_delete_or_management_mutations(self):
        root = Path(__file__).resolve().parents[1]
        role = json.loads((root / "bootstrap" / "state-writer-role.json").read_text(encoding="ascii"))
        self.assertEqual(set(role["DataActions"]), {
            "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read",
            "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write",
        })
        self.assertTrue(all(action.endswith("/read") for action in role["Actions"]))
        self.assertFalse(any("delete" in action.lower() or "*" in action for action in role["Actions"] + role["DataActions"]))
        self.assertEqual(role["NotActions"], [])
        self.assertEqual(role["NotDataActions"], [])


if __name__ == "__main__":
    unittest.main()
