"""Azure CLI-backed workload RBAC administration in a separate login context."""
import json
import os
from pathlib import Path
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
        self.plan, self.apply = plan_object_id, apply_object_id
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
        result = self.invoke(["az", *args, "--only-show-errors", "--output", "json"],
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
        principal = self._az(["ad", "sp", "show", "--id", self.admin_client_id])
        if str(principal.get("id", "")).lower() != self.admin_object_id.lower():
            raise ValueError("Unexpected administration principal object ID")

    def _validate(self, inventory):
        expected = resolve(self.scope, self.config, self.tenant)
        if inventory != expected:
            raise ValueError("Workload inventory differs from resolved configuration")
        pending_plan_mappings(self.scope, inventory, [item["scope"] for item in inventory], self.backend)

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
