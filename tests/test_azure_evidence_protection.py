from pathlib import Path
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "azure_evidence_protection.ps1"


class EvidenceProtectionTests(unittest.TestCase):
    def invoke(self, path, create=False):
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        command = [powershell, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT), "-Path", str(path)]
        if create:
            command.append("-Create")
        return subprocess.run(command, capture_output=True, text=True, check=False)

    @unittest.skipUnless(os.name == "nt", "Windows EFS and ACL behavior is Windows-specific")
    def test_efs_and_restrictive_acl(self):
        with TemporaryDirectory() as parent:
            directory = Path(parent) / "evidence"
            directory.mkdir()
            self.assertNotEqual(self.invoke(directory).returncode, 0)
            directory.rmdir()
            result = self.invoke(directory, create=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.invoke(directory).returncode, 0)
            result = subprocess.run(["icacls", str(directory), "/grant", "*S-1-5-32-545:(OI)(CI)R"], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotEqual(self.invoke(directory).returncode, 0)


if __name__ == "__main__":
    unittest.main()
