"""Reconcile and verify the dedicated backend resource-group deny policy."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

import yaml

HOST = "https://management.azure.com"
POLICY_NAME = "cicd-state-backend-rg-deny"
ASSIGNMENT_NAME = "cicd-state-backend-rg-deny"
UUID = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
GROUP = re.compile(r"^[A-Za-z0-9_.()\-]{1,90}$")


def invoke(method, url, body=None):
    # Git Bash forwards each argument directly to the Azure CLI launcher, so
    # cmd.exe cannot interpret continuation URL query characters as operators.
    if os.name == "nt":
        git = shutil.which("git")
        if not git:
            raise ValueError("Git Bash is required to invoke Azure CLI on Windows")
        bash = next((base / "bin" / "bash.exe" for base in Path(git).resolve().parents
                     if (base / "bin" / "bash.exe").is_file()), None)
        if bash is None:
            raise ValueError("Git Bash executable could not be located")
        args = [str(bash), "-c", 'exec az "$@"', "az"]
    else:
        args = ["az"]
    args += ["rest", "--method", method, "--url", url, "--only-show-errors", "--output", "json"]
    if body is not None:
        args.extend(["--body", json.dumps(body, separators=(",", ":"))])
    result = subprocess.run(args, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def pages(url, call):
    result, visited = [], set()
    while url:
        location = urlsplit(url)
        if location.scheme != "https" or location.netloc.lower() != "management.azure.com" or url in visited:
            raise ValueError("Invalid or repeated Azure pagination link")
        visited.add(url)
        response = call("get", url)
        if not isinstance(response, dict) or not isinstance(response.get("value"), list):
            raise ValueError("Incomplete Azure policy inventory")
        result.extend(response["value"])
        url = response.get("nextLink")
    return result


def ensure(subscription, backend, template, *, call=invoke, create_missing=True):
    if not isinstance(subscription, str) or not UUID.fullmatch(subscription) or not isinstance(backend, str) or not GROUP.fullmatch(backend):
        raise ValueError("Invalid backend subscription or resource group")
    desired = json.loads(Path(template).read_text(encoding="utf-8"))
    with (Path(__file__).resolve().parents[1] / "scopes/global.yaml").open(encoding="utf-8") as stream:
        api = yaml.safe_load(stream)["tenant"]["technical"]["arm_api"]
    base = f"/subscriptions/{subscription}"
    definition_id = f"{base}/providers/Microsoft.Authorization/policyDefinitions/{POLICY_NAME}"
    assignment_id = f"{base}/providers/Microsoft.Authorization/policyAssignments/{ASSIGNMENT_NAME}"
    definitions_url = f"{HOST}{base}/providers/Microsoft.Authorization/policyDefinitions?api-version={api['policy_definitions']}"
    assignments_url = f"{HOST}{base}/providers/Microsoft.Authorization/policyAssignments?api-version={api['policy_assignments']}"
    exemptions_url = f"{HOST}{base}/providers/Microsoft.Authorization/policyExemptions?api-version={api['policy_exemptions']}"

    def verify_definition(item):
        props = item.get("properties", {})
        parameters = props.get("parameters", {})
        return (str(item.get("id", "")).lower() == definition_id.lower() and props.get("mode", "").lower() == "all"
                and props.get("policyRule") == desired["policyRule"] and set(parameters) == {"backendResourceGroup"}
                and parameters["backendResourceGroup"].get("type", "").lower() == "string")

    def verify_assignment(item):
        props = item.get("properties", {})
        params = props.get("parameters", {})
        return (str(item.get("id", "")).lower() == assignment_id.lower()
                and str(props.get("scope", "")).lower() == base.lower()
                and str(props.get("policyDefinitionId", "")).lower() == definition_id.lower()
                and props.get("enforcementMode") == "Default" and props.get("notScopes", []) == []
                and set(params) == {"backendResourceGroup"}
                and str(params["backendResourceGroup"].get("value", "")).lower() == backend.lower())

    definitions = pages(definitions_url, call)
    matches = [item for item in definitions if str(item.get("id", "")).lower() == definition_id.lower()]
    if len(matches) > 1 or (matches and not verify_definition(matches[0])):
        raise ValueError("Conflicting backend policy definition")
    if not matches:
        if not create_missing:
            raise ValueError("Backend policy definition is missing")
        body = {"properties": {key: desired[key] for key in ("mode", "displayName", "description", "parameters", "policyRule")}}
        call("put", f"{HOST}{definition_id}?api-version={api['policy_definitions']}", body)
    definition = call("get", f"{HOST}{definition_id}?api-version={api['policy_definitions']}")
    if not verify_definition(definition):
        raise ValueError("Backend policy definition verification failed")

    assignments = pages(assignments_url, call)
    matches = [item for item in assignments if str(item.get("id", "")).lower() == assignment_id.lower()]
    conflicts = [item for item in assignments if str(item.get("properties", {}).get("policyDefinitionId", "")).lower() == definition_id.lower()
                 and str(item.get("id", "")).lower() != assignment_id.lower()]
    if conflicts or len(matches) > 1 or (matches and not verify_assignment(matches[0])):
        raise ValueError("Conflicting backend policy assignment")
    if not matches:
        if not create_missing:
            raise ValueError("Backend policy assignment is missing")
        body = {"properties": {"displayName": "Protect State backend resource group", "scope": base,
                               "policyDefinitionId": definition_id, "enforcementMode": "Default", "notScopes": [],
                               "parameters": {"backendResourceGroup": {"value": backend}}}}
        call("put", f"{HOST}{assignment_id}?api-version={api['policy_assignments']}", body)
    assignment = call("get", f"{HOST}{assignment_id}?api-version={api['policy_assignments']}")
    if not verify_assignment(assignment):
        raise ValueError("Backend policy assignment verification failed")
    for exemption in pages(exemptions_url, call):
        if not isinstance(exemption, dict) or not isinstance(exemption.get("properties"), dict):
            raise ValueError("Invalid policy exemption inventory")
        props = exemption.get("properties", {})
        if not isinstance(props.get("policyAssignmentId"), str) or not props["policyAssignmentId"]:
            raise ValueError("Invalid policy exemption assignment reference")
        if props["policyAssignmentId"].lower() == assignment_id.lower():
            raise ValueError("Backend policy assignment has an exemption")
    return {"status": "POLICY_CONFIGURATION_VERIFIED", "subscription": subscription,
            "backend_resource_group": backend, "assignment_id": assignment_id}


if __name__ == "__main__":
    try:
        request = json.load(sys.stdin)
        print(json.dumps(ensure(request["subscription"], request["backend"], sys.argv[1]), separators=(",", ":")))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Backend policy verification failed: {exc}", file=sys.stderr)
        sys.exit(1)
