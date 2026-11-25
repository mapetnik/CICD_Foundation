from pathlib import Path
import re
import unittest


ENVIRONMENTS = Path(__file__).resolve().parents[1] / "environments"
PLACEHOLDER = re.compile(r"__[A-Z0-9_]+?__")
SHARED_CONSTANTS = {
    "__TENANT_ID__",
    "__COMPANY_CODE__",
    "__COUNTRY_CODE__",
    "__TFSTATE_STORAGE_ACCOUNT__",
    "__GITHUB_ORG__",
    "__GITHUB_REPO__",
}


class PlaceholderScopeTest(unittest.TestCase):
    def test_placeholder_scope_isolation(self):
        violations = []
        for path in sorted(ENVIRONMENTS.rglob("*.yaml")):
            relative = path.relative_to(ENVIRONMENTS)
            scope = relative.parts[0] if len(relative.parts) > 1 else "tenant"
            prefix = f"__{scope.upper()}_"
            for number, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
                for token in PLACEHOLDER.findall(line):
                    if token not in SHARED_CONSTANTS and not token.startswith(prefix):
                        violations.append(f"environments/{relative.as_posix()}:{number}: {token} requires {prefix}")
        self.assertFalse(violations, "\n".join(violations))
