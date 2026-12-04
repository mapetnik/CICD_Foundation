"""Append a workflow audit event to the external table and Log Analytics."""

from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


TARGETS = {"initialize": "configured-initial", "drain": "draining", "suspend": "suspended",
           "observe": "current", "resume": "active", "destroy": "destroyed"}


def event(env, phase, outcome, plan_hash):
    action, scope = env["RUNNER_ACTION"], env["RUNNER_SCOPE"]
    instance = env.get("RUNNER_INSTANCE", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*", instance):
        raise ValueError("Invalid runner instance")
    if scope not in {"test", "prod"} or (plan_hash and not re.fullmatch("[a-f0-9]{64}", plan_hash)):
        raise ValueError("Invalid audit scope or saved-plan hash")
    run = f"{env['GITHUB_REPOSITORY']}:{env['GITHUB_RUN_ID']}:{env['GITHUB_RUN_ATTEMPT']}:{action}:{scope}:{instance}:{phase}"
    return {
        "EventId": sha256(run.encode()).hexdigest(), "TimeGenerated": datetime.now(timezone.utc).isoformat(),
        "Actor": env["GITHUB_ACTOR"], "TriggeringActor": env.get("GITHUB_TRIGGERING_ACTOR", env["GITHUB_ACTOR"]),
        "Environment": env["RUNNER_AUDIT_ENVIRONMENT"], "Scope": scope, "Instance": instance,
        "Action": action, "TargetState": env.get("RUNNER_AUDIT_TARGET", TARGETS[action]),
        "PlanHash": plan_hash, "Phase": phase, "Outcome": outcome, "WorkflowRun": run,
    }


def main(phase, outcome):
    from azure.core.exceptions import ResourceExistsError
    from azure.data.tables import TableClient
    from azure.identity import AzureCliCredential
    import requests

    plan = Path(os.environ["RUNNER_AUDIT_PLAN_FILE"])
    record = event(os.environ, phase, outcome, plan.read_text().strip() if plan.exists() else "")
    audit_url = os.environ["RUNNER_ADMIN_AUDIT_TABLE_URL"]
    logs_url = os.environ["RUNNER_ADMIN_AUDIT_INGESTION_URL"]
    for url, suffix in ((audit_url, ".table.core.windows.net"), (logs_url, ".ingest.monitor.azure.com")):
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or not parts.hostname.endswith(suffix)
                or parts.netloc != parts.hostname or parts.fragment or (url == audit_url and parts.query)):
            raise ValueError("Unexpected audit service URL")
    credential = AzureCliCredential()
    table = TableClient.from_table_url(audit_url, credential=credential)
    entity = {"PartitionKey": record["Scope"], "RowKey": record["EventId"], **record}
    try:
        table.create_entity(entity)
    except ResourceExistsError:
        existing = table.get_entity(entity["PartitionKey"], entity["RowKey"])
        for field in record.keys() - {"TimeGenerated"}:
            if existing[field] != record[field]:
                raise ValueError("Existing audit event differs from the requested event")
        record["TimeGenerated"] = existing["TimeGenerated"]
    response = requests.post(logs_url, json=[record], timeout=20, allow_redirects=False, headers={
        "Authorization": "Bearer " + credential.get_token("https://monitor.azure.com/.default").token,
    })
    if response.status_code != 204:
        raise RuntimeError("Log Analytics did not acknowledge the admin audit event")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        sys.exit(f"Runner admin audit stopped ({type(exc).__name__})")
