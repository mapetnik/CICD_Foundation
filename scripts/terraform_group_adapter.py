"""Subprocess-backed Terraform adapter for restricted group provisioning."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from deployment_contract import TERRAFORM_VERSION, binding
from pending_group_plan import ADDRESS, validate
from plan_manifest import check_backend
from state_fingerprint import snapshot, require_same_snapshot
from state_integrity_guard import require_apply_controls


class TerraformGroupAdapter:
    def __init__(self, root, config, tenant, client_id, approvals, manifest_factory, *,
                 invoke=subprocess.run, read_snapshot=snapshot, verify_backend=None):
        self.root = Path(root).resolve()
        self.config, self.tenant = config, tenant
        self.client_id, self.approvals, self.manifest_factory = client_id, approvals, manifest_factory
        self.invoke, self.read_snapshot = invoke, read_snapshot
        self.verify_backend = verify_backend
        self.workspace = tempfile.TemporaryDirectory(prefix="rg-provision-")
        self.directory = Path(self.workspace.name)
        self.plans = {}
        self.initialized = set()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.workspace.cleanup()

    def _run(self, root, args):
        env = dict(os.environ)
        for name in env:
            if (name.startswith(("TF_CLI_ARGS", "TF_REATTACH_PROVIDERS", "TF_PLUGIN_CACHE", "AZURE_STORAGE_", "MSI_", "IDENTITY_"))
                    or name in {"TF_WORKSPACE", "ARM_CLIENT_SECRET", "ARM_ACCESS_KEY", "ARM_SAS_TOKEN",
                                "AZURE_CLIENT_SECRET", "AZURE_CLIENT_ID", "AZURE_TENANT_ID"}):
                raise ValueError("Unexpected Terraform or storage override")
        env.update(TF_IN_AUTOMATION="true", TF_DATA_DIR=str(self.directory / root / "data"),
                   TF_CLI_CONFIG_FILE=str(self.directory / "terraform.rc"), ARM_USE_OIDC="true",
                   ARM_USE_AZUREAD="true", ARM_USE_CLI="false", ARM_USE_MSI="false",
                   ARM_RESOURCE_PROVIDER_REGISTRATIONS="none",
                   TF_VAR_resolved_scope_json=json.dumps(self.config, separators=(",", ":")),
                   TF_VAR_resolved_tenant_json=json.dumps(self.tenant, separators=(",", ":")))
        if env.get("ARM_CLIENT_ID", "").lower() != self.client_id.lower():
            raise ValueError("Unexpected provisioning identity")
        result = self.invoke(["terraform", f"-chdir={self.root / 'stacks' / root}", *args],
                             env=env, capture_output=True, check=True)
        return result.stdout

    def require_controls(self, scope, root, backend):
        _, key = binding(scope, root)
        check_backend(backend, key)
        require_apply_controls(self.manifest_factory(scope, root, backend), self.approvals, self.client_id,
                               environment=f"{scope}-rg-provisioner")

    def snapshot(self, scope, root, backend, config):
        return self.read_snapshot(scope, root, backend, config)

    def _initialize(self, scope, root, backend):
        _, key = binding(scope, root)
        check_backend(backend, key)
        if (scope, root) in self.initialized:
            return
        if not (self.root / "stacks" / root / ".terraform.lock.hcl").is_file():
            raise ValueError("Missing Terraform provider lockfile")
        version = json.loads(self._run(root, ["version", "-json"]))
        if version.get("terraform_version") != TERRAFORM_VERSION:
            raise ValueError("Unexpected Terraform version")
        (self.directory / "terraform.rc").write_text("", encoding="ascii")
        (self.directory / root).mkdir(exist_ok=True)
        self._run(root, ["init", "-input=false", "-lockfile=readonly", "-reconfigure",
                         *(f"-backend-config={key}={value}" for key, value in backend.items()),
                         "-backend-config=use_oidc=true", "-backend-config=use_azuread_auth=true"])
        self.initialized.add((scope, root))

    def plan(self, scope, root, backend, expected, *, lock):
        if lock is not True:
            raise ValueError("Native locking is required")
        self._initialize(scope, root, backend)
        if not expected or any(not isinstance(address, str) or not ADDRESS.fullmatch(address) for address in expected):
            raise ValueError("Invalid resource group target")
        path = self.directory / root / "plan.tfplan"
        self._run(root, ["plan", "-input=false", "-lock=true", "-lock-timeout=5m",
                         f"-var=environment={scope}", *(f"-target={address}" for address in sorted(expected)),
                         f"-out={path}"])
        if self.verify_backend is None:
            from saved_plan_backend import verify_saved_backend
            verify_saved_backend(path, backend)
        else:
            self.verify_backend(path, backend)
        plan = json.loads(self._run(root, ["show", "-json", str(path)]))
        validate(plan, expected)
        self.plans[str(path)] = (scope, root, dict(backend), dict(expected), hashlib.sha256(path.read_bytes()).hexdigest())
        return str(path), plan

    def show(self, scope, root, saved):
        record = self.plans.get(str(saved))
        if not record or record[:2] != (scope, root) or hashlib.sha256(Path(saved).read_bytes()).hexdigest() != record[4]:
            raise ValueError("Saved plan is not validated or has changed")
        plan = json.loads(self._run(root, ["show", "-json", str(saved)]))
        validate(plan, record[3])
        return plan

    def apply(self, scope, root, backend, saved, *, lock):
        record = self.plans.get(str(saved))
        if lock is not True or not record or record[:3] != (scope, root, backend):
            raise ValueError("Unvalidated plan or incorrect backend")
        self.require_controls(scope, root, backend)
        before = self.snapshot(scope, root, backend, self.config)
        self.show(scope, root, saved)
        if hashlib.sha256(Path(saved).read_bytes()).hexdigest() != record[4]:
            raise ValueError("Saved plan changed before apply")
        self._run(root, ["apply", "-input=false", "-lock=true", "-lock-timeout=5m", str(saved)])
        self.plans.pop(str(saved))
        after = self.snapshot(scope, root, backend, self.config)
        if (after["state"]["lineage"] != before["state"]["lineage"] or
                after["state"]["serial"] <= before["state"]["serial"]):
            raise ValueError("Post-apply State lineage or serial is invalid")
        require_same_snapshot(dict(before, state=after["state"]), after, generation=True)
        return after
