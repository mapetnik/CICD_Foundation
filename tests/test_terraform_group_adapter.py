import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from terraform_group_adapter import TerraformGroupAdapter

CLIENT = "11111111-1111-1111-1111-111111111111"
BACKEND = {"subscription_id": CLIENT, "resource_group_name": "rg-state", "storage_account_name": "statetest",
           "container_name": "tfstate", "key": "greenfield/test/network.tfstate"}
ADDRESS = 'azurerm_resource_group.network["westeurope"]'
EXPECTED = {ADDRESS: "rg-workload"}


class TerraformGroupAdapterTest(unittest.TestCase):
    def test_mismatched_backend_stops_before_initialization(self):
        calls = []
        def invoke(command, **kwargs):
            calls.append(command)
            raise AssertionError("Terraform must not be invoked")
        with patch.dict(os.environ, {"ARM_CLIENT_ID": CLIENT}, clear=True):
            with TerraformGroupAdapter(ROOT, {}, {}, CLIENT, "{}", lambda *args: {}, invoke=invoke) as adapter:
                with self.assertRaises(ValueError):
                    adapter.plan("test", "02-network", dict(BACKEND, key="greenfield/prod/network.tfstate"), EXPECTED, lock=True)
        self.assertEqual(calls, [])

    def test_subprocess_failure_stops_before_planning(self):
        calls = []
        def invoke(command, **kwargs):
            calls.append(command[2])
            raise subprocess.CalledProcessError(1, command)
        with patch.dict(os.environ, {"ARM_CLIENT_ID": CLIENT}, clear=True):
            with TerraformGroupAdapter(ROOT, {}, {}, CLIENT, "{}", lambda *args: {}, invoke=invoke) as adapter:
                with self.assertRaises(subprocess.CalledProcessError):
                    adapter.plan("test", "02-network", BACKEND, EXPECTED, lock=True)
        self.assertEqual(calls, ["version"])

    def test_locked_plan_apply_validation_and_cleanup(self):
        calls = []
        state = {"serial": 1}
        plan = {"resource_changes": [{"address": ADDRESS, "mode": "managed", "type": "azurerm_resource_group",
                "change": {"actions": ["create"], "before": None, "after": {"name": "rg-workload"}}}]}

        def invoke(command, **kwargs):
            args = command[2:]
            calls.append(args)
            if args[0] == "version": return subprocess.CompletedProcess(command, 0, b'{"terraform_version":"1.9.5"}')
            if args[0] == "plan":
                Path(next(arg[5:] for arg in args if arg.startswith("-out="))).write_bytes(b"saved")
            if args[0] == "apply": state["serial"] += 1
            if args[0] == "show": return subprocess.CompletedProcess(command, 0, json.dumps(plan).encode())
            return subprocess.CompletedProcess(command, 0, b"")

        def read_snapshot(scope, root, backend, config):
            return {"state": {"backend": backend, "lineage": "same", "serial": state["serial"],
                              "content_sha256": str(state["serial"]), "etag": str(state["serial"])}, "dependencies": {}}

        with patch.dict(os.environ, {"ARM_CLIENT_ID": CLIENT}, clear=True):
            with TerraformGroupAdapter(ROOT, {}, {}, CLIENT, "{}", lambda *args: {}, invoke=invoke,
                                       read_snapshot=read_snapshot, verify_backend=lambda *args: None) as adapter:
                directory = adapter.directory
                with self.assertRaisesRegex(ValueError, "Unvalidated"):
                    adapter.apply("test", "02-network", BACKEND, "unvalidated", lock=True)
                saved, _ = adapter.plan("test", "02-network", BACKEND, EXPECTED, lock=True)
                self.assertEqual([entry[0] for entry in calls[:4]], ["version", "init", "plan", "show"])
                self.assertIn("-lockfile=readonly", calls[1])
                self.assertIn("-lock=true", calls[2])
                self.assertIn("-lock-timeout=0s", calls[2])
                self.assertIn("-target=" + ADDRESS, calls[2])
                adapter.apply("test", "02-network", BACKEND, saved, lock=True)
                self.assertIn("-lock=true", next(entry for entry in calls if entry[0] == "apply"))
                self.assertIn("-lock-timeout=0s", next(entry for entry in calls if entry[0] == "apply"))
                with self.assertRaises(ValueError):
                    adapter.apply("test", "02-network", BACKEND, saved, lock=True)
            self.assertFalse(directory.exists())


if __name__ == "__main__":
    unittest.main()
