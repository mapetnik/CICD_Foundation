"""Azure CLI-backed workload RBAC administration in a separate login context."""
import json
import os
from pathlib import Path
import shutil
import subprocess

from assign_workload_rbac import READER, ROLE, UUID, reconcile as reconcile_roles
from resolve_workload_scopes import pending_plan_mappings, resolve


class WorkloadRbacAdapter:
    def __init__(self, scope, config, tenant, *, admin_client_id, admin_object_id,
                 provisioner_client_id, plan_client_id, apply_client_id, provisioner_object_id,
                 plan_object_id, apply_object_id, azure_config_dir, template,
                 invoke=subprocess.run):
        ids = (admin_client_id, admin_object_id, provisioner_client_id, plan_client_id, apply_client_id,
               provisioner_object_id, plan_object_id, apply_object_id)
        if any(not isinstance(value, str) or not UUID.fullmatch(value) for value in ids):
            raise ValueError("Invalid administration or routine identity ID")
        if len({v.lower() for v in (admin_client_id, provisioner_client_id, plan_client_id, apply_client_id)}) != 4:
            raise ValueError("Administrator and routine client identities must be distinct")
        if len({v.lower() for v in (admin_object_id, provisioner_object_id, plan_object_id, apply_object_id)}) != 4:
            raise ValueError("Administrator and routine principals must be distinct")
        self.scope, self.config, self.tenant = scope, config, tenant
        self.subscription = config["global"]["subscription_id"]
        self.tenant_id = config["global"]["tenant_id"]
        self.backend = config["global"]["state_backend"]["resource_group_name"]
        self.admin_client_id, self.admin_object_id = admin_client_id, admin_object_id
        self.identity_pairs = ((admin_client_id, admin_object_id), (provisioner_client_id, provisioner_object_id),
                               (plan_client_id, plan_object_id), (apply_client_id, apply_object_id))
        self.plan, self.apply = plan_object_id, apply_object_id
        self.provisioner = provisioner_object_id
        self.template, self.invoke = Path(template), invoke
        path = Path(azure_config_dir)
        if not path.is_absolute() or not path.is_dir():
            raise ValueError("A separate existing Azure administration context is required")
        self.azure_config_dir = str(path.resolve())
        routine_dir = Path(os.environ.get("AZURE_CONFIG_DIR", str(Path.home() / ".azure"))).resolve()
        if path.resolve() == routine_dir:
            raise ValueError("Administration context must differ from the runtime Azure context")

    def _az(self, args, data=None):
        env = dict(os.environ, AZURE_CONFIG_DIR=self.azure_config_dir)
        executable = shutil.which("az") or "az"
        result = self.invoke([executable, *args, "--only-show-errors", "--output", "json"],
                             input=data, text=True, capture_output=True, check=True, env=env)
        return json.loads(result.stdout)

    def _authorize(self):
        account = self._az(["account", "show", "--subscription", self.subscription])
        user = account.get("user", {})
        if (account.get("environmentName") != "AzureCloud" or
                str(account.get("id", "")).lower() != self.subscription.lower() or
                str(account.get("tenantId", "")).lower() != self.tenant_id.lower() or
                user.get("type") != "servicePrincipal" or
                str(user.get("name", "")).lower() != self.admin_client_id.lower()):
            raise ValueError("Unexpected Azure administration identity or subscription")
        for client_id, object_id in self.identity_pairs:
            principal = self._az(["ad", "sp", "show", "--id", client_id])
            if str(principal.get("id", "")).lower() != object_id.lower():
                raise ValueError("Azure client and principal object IDs do not match")

    def _validate(self, inventory):
        expected = resolve(self.scope, self.config, self.tenant)
        if inventory != expected:
            raise ValueError("Workload inventory differs from resolved configuration")
        pending_plan_mappings(self.scope, inventory, [item["scope"] for item in inventory], self.backend)

    def verify_authorization(self, evidence_file):
        """Re-read protection configuration and review independently supplied evidence.

        The review is not an Azure enforcement test; the live execution guard
        must remain until that separate validation is complete.
        """
        from backend_policy_assignment import ensure
        from plan_manifest import strict_json
        from state_security_evidence import authorize_provisioner
        self._authorize()
        path = Path(evidence_file)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("Independent authorization evidence is missing")
        evidence = strict_json(path.read_bytes())
        def rest(method, url, body=None):
            if method != "get" or body is not None:
                raise ValueError("Runtime policy verification must be read-only")
            return self._az(["rest", "--method", "get", "--url", url])
        status = ensure(self.subscription, self.backend, self.template.parent / "backend-resource-group-policy.json",
                        call=rest, create_missing=False)
        locks = self._az(["lock", "list", "--subscription", self.subscription, "--resource-group", self.backend])
        lock_id = f"/subscriptions/{self.subscription}/resourceGroups/{self.backend}/providers/Microsoft.Authorization/locks/cicd-state-backend-protection".lower()
        if not isinstance(locks, list) or sum(1 for lock in locks if str(lock.get("id", "")).lower() == lock_id
                                              and lock.get("level") == "CanNotDelete") != 1:
            raise ValueError("Backend deletion lock is missing or ambiguous")
        role = strict_json((self.template.parent / "resource-group-provisioner-role.json").read_bytes())
        definitions = self._az(["role", "definition", "list", "--subscription", self.subscription, "--name", role["Name"]])
        if not isinstance(definitions, list) or len(definitions) != 1:
            raise ValueError("Provisioner role definition is missing or ambiguous")
        definition = definitions[0]
        role_id = definition.get("name", "")
        perms = definition.get("permissions", [])
        if (not UUID.fullmatch(str(role_id)) or len(perms) != 1 or
                any(sorted(perms[0].get(field[0].lower() + field[1:], [])) != sorted(role[field])
                    for field in ("Actions", "NotActions", "DataActions", "NotDataActions"))):
            raise ValueError("Provisioner role definition does not match the reviewed role")
        scope = f"/subscriptions/{self.subscription}"
        assignments = self._az(["role", "assignment", "list", "--subscription", self.subscription,
                                "--assignee", self.provisioner, "--scope", scope, "--role", role_id])
        if not isinstance(assignments, list) or not any(
            str(item.get("scope", "")).lower() == scope.lower()
            and str(item.get("principalId", "")).lower() == self.provisioner.lower()
            and str(item.get("roleDefinitionId", "")).lower().endswith("/" + role_id.lower())
            and not item.get("condition") for item in assignments
        ):
            raise ValueError("Provisioner subscription assignment is not verified")
        if not any(item.get("principal_id") == self.provisioner.lower() and item.get("principal_type") == "ServicePrincipal"
                   and item.get("scope", "").lower() == scope.lower() and item.get("role_id", "").lower() == role_id.lower()
                   and item.get("conditional") is False for item in evidence["export"]["assignments"]):
            raise ValueError("Evidence does not include the current provisioner role assignment")
        return authorize_provisioner(evidence["export"], scope=self.scope, subscription=self.subscription,
                                     backend=self.backend, principal=self.provisioner, policy_status=status,
                                     lock_verified=True, enforcement_attestation=evidence["policy_enforcement"],
                                     role_template=role)

    def pending(self, inventory):
        self._validate(inventory)
        self._authorize()
        result = []
        for group in inventory:
            exists = self._az(["group", "exists", "--subscription", self.subscription, "--name", group["name"]])
            if type(exists) is not bool:
                raise ValueError("Invalid resource group existence response")
            if not exists:
                result.append(group["scope"])
        return result

    def reconcile(self, inventory):
        self._validate(inventory)
        self._authorize()
        report = reconcile_roles(self.subscription, self.backend, inventory, self.plan, self.apply,
                                 self.template, invoke=self._az)
        if report["assigned"]:
            definitions = self._az(["role", "definition", "list", "--subscription", self.subscription, "--name", ROLE])
            if not isinstance(definitions, list) or len(definitions) != 1 or not UUID.fullmatch(str(definitions[0].get("name", ""))):
                raise ValueError("Workload role verification failed")
            role_id = definitions[0]["name"]
            for scope in report["assigned"]:
                for principal, role in ((self.plan, READER), (self.apply, role_id)):
                    assignments = self._az(["role", "assignment", "list", "--subscription", self.subscription,
                                            "--assignee", principal, "--scope", scope, "--role", role])
                    if not isinstance(assignments, list) or not any(
                        str(item.get("scope", "")).lower() == scope.lower()
                        and str(item.get("principalId", "")).lower() == principal.lower()
                        and str(item.get("roleDefinitionId", "")).lower().endswith("/" + role.lower())
                        and not item.get("condition") for item in assignments
                    ):
                        raise ValueError("Required workload assignment not verified")
        return report
