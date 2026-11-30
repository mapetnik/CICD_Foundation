import json
from pathlib import Path
import subprocess
import shutil
import sys
from types import SimpleNamespace
import unittest
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bootstrap_state_init as bootstrap


def scope(subscription, account):
    return {"global": {"subscription_id": subscription, "state_backend": {
        "resource_group_name": "fixture-rg", "storage_account_name": account, "container_name": "tfstate"}}}


class BootstrapStateTests(unittest.TestCase):
    def setUp(self):
        self.test = scope("00000000-0000-0000-0000-000000000001", "fixturetest")
        self.prod = scope("00000000-0000-0000-0000-000000000002", "fixtureprod")

    def test_all_ten_bindings_and_create_only(self):
        targets = bootstrap.bindings(self.test, self.prod)
        self.assertEqual(len(targets), 10)
        calls, states = [], []
        def invoke(args, **kwargs):
            calls.append(args)
            if args[3] == "exists":
                return SimpleNamespace(stdout=b'{"exists":false}')
            self.assertEqual(args[3], "upload")
            self.assertEqual(args[args.index("--if-none-match") + 1], "*")
            self.assertEqual(args[args.index("--overwrite") + 1], "false")
            self.assertEqual(args[args.index("--auth-mode") + 1], "login")
            states.append(json.loads(Path(args[args.index("--file") + 1]).read_text()))
            return SimpleNamespace(stdout=b"")
        self.assertEqual(len(bootstrap.initialize(targets, invoke=invoke)), 10)
        self.assertEqual(len(calls), 20)
        self.assertEqual(len({state["lineage"] for state in states}), 10)
        self.assertTrue(all(state["version"] == 4 and state["resources"] == [] for state in states))
        self.assertEqual(targets[0][2]["key"], "00-tenant-identity-sec.tfstate")
        self.assertEqual(targets[-1][2]["key"], "greenfield/w365.tfstate")

    def test_existing_blob_is_never_uploaded_and_failure_stops(self):
        targets = bootstrap.bindings(self.test, self.prod)
        calls = []
        def exists(args, **kwargs):
            calls.append(args)
            return SimpleNamespace(stdout=b'{"exists":true}')
        self.assertTrue(all(status == "EXISTS" for _, _, status in bootstrap.initialize(targets, invoke=exists)))
        self.assertEqual(len(calls), 10)
        def fails(args, **kwargs):
            raise subprocess.CalledProcessError(1, args)
        with self.assertRaises(subprocess.CalledProcessError):
            bootstrap.initialize(targets, invoke=fails)
        with self.assertRaises(ValueError):
            bootstrap.initialize(targets, invoke=lambda *args, **kwargs: SimpleNamespace(stdout=b'{"exists":"false"}'))

    def test_cross_scope_collisions_are_rejected(self):
        self.prod["global"]["subscription_id"] = self.test["global"]["subscription_id"]
        with self.assertRaises(ValueError):
            bootstrap.bindings(self.test, self.prod)

    def test_terraform_195_reads_all_generated_states(self):
        executable = os.environ.get("TERRAFORM_195", "terraform")
        if not shutil.which(executable):
            self.skipTest("Terraform 1.9.5 is not available")
        version = json.loads(subprocess.check_output([executable, "version", "-json"]))
        self.assertEqual(version["terraform_version"], "1.9.5")
        states = []
        targets = bootstrap.bindings(self.test, self.prod)
        by_key = {backend["key"]: stack for _, stack, backend in targets}
        def invoke(args, **kwargs):
            if args[3] == "exists":
                return SimpleNamespace(stdout=b'{"exists":false}')
            path = Path(args[args.index("--file") + 1])
            stack = by_key[args[args.index("--name") + 1]]
            root = Path(__file__).resolve().parents[1] / "stacks" / stack
            parsed = json.loads(subprocess.check_output([executable, f"-chdir={root}", "show", "-json", str(path)]))
            states.append(parsed)
            return SimpleNamespace(stdout=b"")
        bootstrap.initialize(targets, invoke=invoke)
        self.assertEqual(len(states), 10)
        self.assertTrue(all(state.get("format_version", "").startswith("1.") for state in states))
        self.assertTrue(all(not state.get("values", {}).get("root_module", {}).get("resources") for state in states))


if __name__ == "__main__":
    unittest.main()
