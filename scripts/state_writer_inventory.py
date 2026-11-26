"""Block the secure deployment path while uncoordinated writers remain."""

import argparse
import ast
from pathlib import Path
import re
import sys

import yaml


# These are executable mutation endpoints. Dispatchers and documented manual
# recovery commands are accounted for in the deployment guide.
LEGACY_WRITERS = {
    f"scripts/runner-{operation}.{extension}": "platform-ops"
    for operation in ("initialize", "destroy") for extension in ("py", "sh")
}
COORDINATED_WRITERS = {"scripts/secure_rollout.py"}
OFFLINE_WRAPPERS = {"scripts/deployment_contract.py"}
# Runner pool leases are for the operations journal, outside Terraform storage.
OPS_LEASE = {"modules/github-vmss-runners/runtime/pool_lease.py"}
OPERATION = r"(?:plan|apply|destroy|import|force-unlock|refresh|taint|untaint|state\s+(?:push|mv|rm|replace-provider)|workspace\s+(?:new|delete))"
WRITER_COMMAND = re.compile(
    rf'\bterraform(?:\.exe)?(?:\s+["\x27]?-chdir=\S+)?\s+{OPERATION}\b'
    r'|\bterraform(?:\.exe)?(?:\s+["\x27]?-chdir=\S+)?\s+init\b(?![^;|&\n]*-backend=false(?:\s|$))'
    r'|\bterraform(?:\.exe)?(?:\s+-chdir=\S+)?\s+init\b[^;|&\n]*-(?:backend=true|migrate-state|force-copy)\b'
    r'|\baz\s+storage\s+blob\s+(?:upload(?:-batch)?|delete(?:-batch)?|undelete|restore|copy|sync|set-tier|'
    r'lease\s+(?:acquire|break|change|renew|release)|(?:metadata|properties)\s+update)\b'
    r'|\bazcopy(?:\.exe)?\s+(?:copy|sync|remove)\b'
    r'|\b(?:Set|Remove|Copy|Start)-AzStorageBlob\w*\b(?=\s+-)'
    r'|\bcurl(?:\.exe)?\b[^;|&\n]*(?:--upload-file|-T\s|(?:-X|--request)\s+(?:PUT|DELETE|PATCH))'
    r'|\baz\s+rest\b[^;|&\n]*--method\s+(?:put|post|delete|patch)\b'
    r'|\$(?:\{)?(?:TF|TERRAFORM)(?:\})?\s+(?:apply|destroy|init|state|import)\b'
    r'|\bterraform(?:\.exe)?(?:\s+-chdir=\S+)?\s+\$'
    r'|\b(?:eval|Invoke-Expression)\b[^\n]*(?:terraform|\$TF\b)',
    re.I,
)
SDK_WRITE = {"upload_blob", "delete_blob", "undelete_blob", "start_copy_from_url",
             "acquire_lease", "break_lease", "release_lease", "renew_lease",
             "set_blob_metadata", "set_http_headers"}


def shell_writer(source):
    source = source.replace("\\\n", " ").replace("`\n", " ")
    aliases = re.findall(r'(?m)^\s*(?:export\s+)?([A-Za-z_]\w*)=["\x27]?terraform(?:\.exe)?["\x27]?\s*$', source)
    for alias in aliases:
        source = re.sub(rf'\$(?:{alias}\b|\{{{alias}\}})', "terraform", source)
    for line in re.split(r"[;|&\n]+", source):
        line = line.strip()
        if line.startswith("#"):
            continue
        if line.startswith(("echo ", "printf ", "Write-Host ")) and not re.search(r"(?<!\\)(?:\$\(|`)", line):
            continue
        # YAML delivers shell code as scalars. Quotes around CLI words do not
        # change their interpretation as commands and subcommands.
        if WRITER_COMMAND.search(line.replace('"', "").replace("'", "")):
            return True
    return False


def yaml_scripts(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in {"run", "script", "before_script", "after_script"}:
                for script in value if isinstance(value, list) else [value]:
                    if isinstance(script, str):
                        yield script
            elif isinstance(value, (dict, list)):
                yield from yaml_scripts(value)
    elif isinstance(node, list):
        for item in node:
            yield from yaml_scripts(item)


def python_writer(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            parts = [
                item.value if isinstance(item, ast.Constant) and isinstance(item.value, str)
                else "terraform" if isinstance(item, ast.Starred) and isinstance(item.value, ast.Name)
                and item.value.id == "terraform" else "<dynamic>"
                for item in node.elts
            ]
            if shell_writer(" ".join(parts)):
                return True
            if parts[:1] == ["terraform"] and "<dynamic>" in parts and not set(parts[1:]) & {
                "version", "fmt", "show", "output", "validate", "-backend=false",
            }:
                return True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in SDK_WRITE:
                return True
            if isinstance(node.func, ast.Attribute) and node.func.attr in {
                "run", "call", "Popen", "check_call", "check_output", "system",
            } and any(isinstance(item, ast.Constant) and isinstance(item.value, str)
                      and shell_writer(item.value) for item in node.args):
                return True
    return False


def writer_paths(root):
    paths = set()
    for path in root.rglob("*"):
        entry = path.relative_to(root).as_posix()
        if any(part.startswith(".") and part not in {".github", ".gitlab-ci.yml", ".gitlab"}
               or part in {"tests", "__pycache__", "node_modules", "venv"} for part in Path(entry).parts):
            continue
        if not path.is_file() or path.suffix not in {".py", ".sh", ".ps1", ".yml", ".yaml", ".bash"}:
            continue
        if path.suffix in {".yaml", ".yml"} and not entry.startswith((".github/", ".gitlab")):
            continue
        source = path.read_text(encoding="utf-8-sig")
        if path.suffix == ".py":
            writer = python_writer(ast.parse(source, filename=entry))
        elif path.suffix in {".yaml", ".yml"}:
            writer = any(shell_writer(script) for script in yaml_scripts(yaml.safe_load(source)))
        else:
            writer = shell_writer(source)
        if writer:
            paths.add(entry)
    return paths


def privileged_blocked(path):
    source = path.read_text(encoding="utf-8")
    message = "Runner state writes are blocked pending coordinated privileged migration."
    if path.suffix == ".sh":
        prefix, marker, _ = source.partition(f'{message}" >&2\nexit 2\nbash scripts/generate-backend-config.sh')
        return bool(marker) and not shell_writer(prefix)
    return f'if __name__ == "__main__":\n    raise SystemExit("{message}")\n' in source


def violations(root):
    allowed = COORDINATED_WRITERS | OFFLINE_WRAPPERS | OPS_LEASE
    for entry in sorted(writer_paths(root) - allowed):
        if entry in LEGACY_WRITERS and privileged_blocked(root / entry):
            continue
        yield f"UNKNOWN_WRITER {entry}"


def require_coordinated_writers(root):
    problems = list(violations(root))
    if problems:
        raise ValueError("An uncoordinated repository state writer remains; cutover is blocked: " + ", ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        require_coordinated_writers(args.root)
    except (ValueError, OSError, SyntaxError, yaml.YAMLError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Terraform state writer policy passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
