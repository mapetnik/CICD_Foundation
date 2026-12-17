import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


class StateWriterPolicyTest(unittest.TestCase):
    def gate(self, root):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/state_writer_inventory.py"), "--root", str(root)],
            capture_output=True, text=True,
        )

    def test_cli_rejects_temporary_uncoordinated_writer(self):
        fixtures = {
            ".github/workflows/rogue.yml": 'jobs: {rogue: {steps: [{run: "command terraform apply tfplan"}]}}',
            ".github/actions/rogue/action.yml": 'runs: {steps: [{run: "az storage blob upload --file state"}]}',
            ".gitlab-ci.yml": 'rogue: {script: ["az storage blob lease release --lease-id id"]}',
            "wrapper.py": 'import subprocess\nsubprocess.run(["terraform", "state", "push", path])\n',
            "wrapper.ps1": '& terraform.exe "init" "-reconfigure"\n',
            "wrapper.sh": '$TF destroy\n',
            "alias.sh": 'TOOL=terraform\n"$TOOL" apply tfplan\n',
            "override.sh": 'terraform init -backend=false -backend=true\n',
            "substitution.sh": 'echo "$(terraform apply tfplan)"\n',
            "chained.sh": 'echo starting; terraform import address id\n',
        }
        for name, source in fixtures.items():
            with self.subTest(name=name), TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
                result = self.gate(root)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"UNKNOWN_WRITER {name}", result.stderr)

    def test_cli_accepts_repository_coordinated_writer(self):
        result = self.gate(ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_bootstrap_policy_exemption_does_not_allow_state_writes(self):
        from state_writer_inventory import writer_paths

        entry = "bootstrap/00-bootstrap-all.sh"
        source = (ROOT / entry).read_text(encoding="ascii")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / entry
            path.parent.mkdir()
            path.write_text(source, encoding="ascii")
            self.assertNotIn(entry, writer_paths(root))
            for mutation in (
                'az storage blob upload --file state',
                'az rest --method delete --url "$state_blob_url"',
                'terraform state push state.json',
            ):
                with self.subTest(mutation=mutation):
                    path.write_text(source + "\n" + mutation + "\n", encoding="ascii")
                    self.assertIn(entry, writer_paths(root))
            path.write_text(source.replace("/policyExemptions/", "/storageAccounts/"), encoding="ascii")
            self.assertIn(entry, writer_paths(root))
            path.unlink()
            path = root / "other.sh"
            path.write_text(source, encoding="ascii")
            self.assertIn("other.sh", writer_paths(root))

    def test_runner_backend_init_requires_writer_queue(self):
        import state_writer_inventory as inventory
        import yaml

        source = (ROOT / ".github/workflows/runner-admin.yml").read_text(encoding="utf-8")
        document = yaml.safe_load(source)
        document["jobs"]["administer"]["concurrency"]["group"] = "unrelated"
        with TemporaryDirectory() as directory:
            path = Path(directory) / ".github/workflows/runner-admin.yml"
            path.parent.mkdir(parents=True)
            path.write_text(yaml.safe_dump(document), encoding="utf-8")
            self.assertIn(".github/workflows/runner-admin.yml", inventory.writer_paths(Path(directory)))

    def test_preview_and_drift_stop_before_init_on_missing_or_unreadable_state(self):
        import secure_rollout
        from state_fingerprint import read_fingerprint

        backend = {
            "resource_group_name": "rg-test-state", "storage_account_name": "teststateaccount",
            "container_name": "tfstate", "key": "greenfield/test/network.tfstate",
            "subscription_id": "11111111-1111-1111-1111-111111111111",
        }
        for caller in ("deploy.yml", "drift-detection.yml"):
            workflow = (ROOT / ".github/workflows" / caller).read_text(encoding="utf-8")
            self.assertIn("uses: ./.github/workflows/terraform-plan.yml", workflow)
            if caller == "drift-detection.yml":
                self.assertIn("drift: true", workflow)
            for error in ("BlobNotFound", "AuthorizationPermissionMismatch"):
                with self.subTest(caller=caller, error=error), TemporaryDirectory() as directory:
                    def invoke(argv, **kwargs):
                        self.assertEqual(argv[:4], ["az", "storage", "blob", "show"])
                        self.assertIn(backend["key"], argv)
                        return subprocess.CompletedProcess(argv, 1, b"", error.encode())

                    args = ["secure_rollout.py", "drift", "test", "network", "all", "all", directory]
                    with patch.object(sys, "argv", args), patch.dict(os.environ, SECURE_ROLE="plan"), \
                            patch.object(secure_rollout, "context", return_value=({"backend": backend}, {}, [])), \
                            patch.object(secure_rollout, "require_identity"), \
                            patch.object(secure_rollout, "snapshot",
                                         side_effect=lambda *args: read_fingerprint(backend, invoke=invoke)), \
                            patch.object(secure_rollout, "initialize") as init:
                        self.assertEqual(secure_rollout.main(), 1)
                        init.assert_not_called()
