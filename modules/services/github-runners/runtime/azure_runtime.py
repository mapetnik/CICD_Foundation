"""Azure resource and Table adapters for the private runner services."""

import re
import secrets
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.data.tables import UpdateMode
import requests

from pool_store import PoolStore
from runner_lifecycle import Instance, Registration, ReconciliationRequired, registration_cleanup_allowed


class AzureVMSS:
    def __init__(self, credential, resource_id):
        if not re.fullmatch(
            r"/subscriptions/[0-9a-fA-F-]+/resourceGroups/[\w.()-]+/providers/Microsoft\.Compute/virtualMachineScaleSets/[\w-]+",
            resource_id,
        ):
            raise ValueError("Invalid runner VMSS resource ID")
        self.credential = credential
        self.base = "https://management.azure.com" + resource_id

    def request(self, method, url, **kwargs):
        origin = urlsplit(url)
        if origin.scheme != "https" or origin.netloc != "management.azure.com":
            raise ValueError("Unexpected ARM endpoint")
        response = requests.request(
            method, url, headers={"Authorization": "Bearer " + self.credential.get_token(
                "https://management.azure.com/.default"
            ).token}, timeout=20, allow_redirects=False, **kwargs,
        )
        response.raise_for_status()
        if response.status_code >= 300:
            raise ReconciliationRequired("Unexpected ARM response")
        return response

    def call(self, method, suffix="", **kwargs):
        return self.request(method, self.base + suffix, params={"api-version": "2025-04-01"}, **kwargs)

    def instances(self):
        page = self.call("GET", "/virtualMachines").json()
        while True:
            for item in page["value"]:
                yield Instance(str(item["instanceId"]), item["properties"]["vmId"])
            if not page.get("nextLink"):
                break
            page = self.request("GET", page["nextLink"]).json()

    def get_instance(self, instance_id):
        if not str(instance_id).isdigit():
            raise ValueError("Invalid Uniform instance ID")
        instance = self.call("GET", "/virtualMachines/" + str(instance_id)).json()
        return Instance(str(instance["instanceId"]), instance["properties"]["vmId"])

    def snapshot(self):
        return self.call("GET").json()["sku"]["capacity"], set(self.instances())

    def provisioning_idle(self):
        return self.call("GET").json()["properties"]["provisioningState"] == "Succeeded"

    def provisioning_failed(self, instance):
        if not str(instance.instance_id).isdigit():
            return False
        properties = self.call("GET", "/virtualMachines/" + str(instance.instance_id)).json()["properties"]
        return properties["vmId"] == instance.vm_id and properties["provisioningState"] == "Failed"

    def scale_out(self, capacity):
        self.call("PATCH", json={"sku": {"capacity": capacity}})

    def delete_instance_and_wait(self, instance_id):
        import time

        if not str(instance_id).isdigit():
            raise ValueError("Invalid Uniform instance ID")
        response = self.call("POST", "/delete", json={"instanceIds": [str(instance_id)]})
        if response.status_code != 202:
            return
        url = response.headers.get("Azure-AsyncOperation") or response.headers.get("Location")
        if not url:
            raise ReconciliationRequired("ARM did not return an operation URL")
        for _ in range(20):
            time.sleep(3)
            response = self.request("GET", url)
            outcome = response.json().get("status") if response.content else None
            if outcome == "Succeeded" or (outcome is None and response.status_code in {200, 204}):
                return
            if outcome in {"Failed", "Canceled", "Cancelled"}:
                break
        raise ReconciliationRequired("Instance delete did not complete successfully")

    def wait_for_convergence(self):
        import time

        for _ in range(10):
            capacity, instances = self.snapshot()
            if capacity == len(instances):
                return capacity, instances
            time.sleep(3)
        raise ReconciliationRequired("Instance inventory did not converge")


class RuntimeStore(PoolStore):
    def __init__(self, table, lease_blob, pool_name, admission_table=None, registration_timeout_minutes=15):
        super().__init__(table, lease_blob, pool_name, admission_table)
        if not 1 <= registration_timeout_minutes <= 120:
            raise ValueError("Invalid registration timeout")
        self.registration_timeout_minutes = registration_timeout_minutes

    def initialize(self, suspended):
        try:
            self.admission_table.create_entity({
                "PartitionKey": self.pool_name, "RowKey": "admission",
                "state": "drained" if suspended else "active",
                "generation": 0, "suspension_requested": suspended,
            })
        except ResourceExistsError:
            pass
        return self.get_pool()

    def _new(self, key, **fields):
        entity = {"PartitionKey": self.pool_name, "RowKey": key, **fields}
        try:
            self.table.create_entity(entity)
        except ResourceExistsError:
            pass
        return self.table.get_entity(self.pool_name, key)

    def registration_for(self, instance):
        entity = self.table.get_entity(self.pool_name, "vm-" + instance.vm_id)
        return self._registration(entity)

    @staticmethod
    def _registration(entity):
        return Registration(
            Instance(entity["instance_id"], entity["vm_id"]), entity["generation"],
            entity["name"], entity.metadata["etag"], entity["state"], entity.get("runner_id"),
        )

    def reserve(self, instance, generation):
        return self._registration(self._new(
            "vm-" + instance.vm_id, **asdict(instance), generation=generation,
            name="runner-" + instance.vm_id, state="reserved",
        ))

    def _replace(self, entity, etag):
        self.table.update_entity(entity, mode=UpdateMode.REPLACE, etag=etag,
                                 match_condition=MatchConditions.IfNotModified)

    def compare_and_set(self, prior, updated):
        values = {
            "PartitionKey": self.pool_name, "RowKey": "vm-" + prior.instance.vm_id,
            **asdict(updated.instance), "generation": updated.generation,
            "name": updated.name, "state": updated.state,
        }
        if updated.runner_id is not None:
            values["runner_id"] = updated.runner_id
        self._replace(values, prior.etag)
        return self.registration_for(updated.instance)

    def new_challenge(self, instance):
        now = datetime.now(timezone.utc)
        key = "challenge-" + secrets.token_hex(24)
        row = self._new(key, instance_id=instance.instance_id, vm_id=instance.vm_id,
                        nonce=str(secrets.randbelow(9_000_000_000) + 1_000_000_000),
                        created_at=now.isoformat(), expires_at=(now + timedelta(minutes=2)).isoformat())
        return {"id": key, "nonce": row["nonce"]}

    def get_challenge(self, key):
        if not re.fullmatch(r"challenge-[0-9a-f]{48}", key):
            raise PermissionError("Invalid challenge")
        try:
            entity = self.table.get_entity(self.pool_name, key)
        except ResourceNotFoundError:
            raise PermissionError("Challenge has expired or was consumed") from None
        return SimpleNamespace(
            key=key, instance_id=entity["instance_id"], vm_id=entity["vm_id"],
            nonce=entity["nonce"], created_at=datetime.fromisoformat(entity["created_at"]),
            expires_at=datetime.fromisoformat(entity["expires_at"]), etag=entity.metadata["etag"],
        )

    def consume_challenge(self, challenge):
        try:
            self.table.delete_entity(self.pool_name, challenge.key, etag=challenge.etag,
                                     match_condition=MatchConditions.IfNotModified)
        except (ResourceModifiedError, ResourceNotFoundError):
            return False
        return True

    def list_registrations(self):
        rows = self.table.query_entities(
            "PartitionKey eq @pool and RowKey ge 'vm-' and RowKey lt 'vm.'",
            parameters={"pool": self.pool_name},
        )
        return [self._registration(row) for row in rows]

    def read_pending_receipt(self, delivery):
        row = self.table.get_entity("github", delivery)
        return None if row.get("processed") else row

    def pending_delivery_ids(self):
        return (row["RowKey"] for row in self.table.query_entities(
            "PartitionKey eq 'github'", select=["RowKey", "processed"],
        ) if not row.get("processed"))

    def jobs(self):
        return list(self.table.query_entities(
            "PartitionKey eq @pool and RowKey ge 'job-' and RowKey lt 'job.'",
            parameters={"pool": self.pool_name},
        ))

    def apply_job_and_commit_receipt(self, receipt, job):
        # A crash between these writes is safe: the job key is stable and
        # processing re-reads the current job from GitHub before retrying.
        self.apply_job(job)
        self.table.update_entity(
            {"PartitionKey": "github", "RowKey": receipt["RowKey"], "processed": True},
            etag=receipt.metadata["etag"], match_condition=MatchConditions.IfNotModified,
        )

    def apply_job(self, job):
        row_key = f"job-{job['id']}"
        fields = {
            "PartitionKey": self.pool_name, "RowKey": row_key,
            "job_id": job["id"], "status": job["status"], "runner_id": job.get("runner_id") or 0,
        }
        if job["status"] == "queued":
            try:
                previous = self.table.get_entity(self.pool_name, row_key)
            except ResourceNotFoundError:
                previous = {}
            fields["queued_at"] = job.get("created_at") or previous.get("queued_at") or datetime.now(timezone.utc).isoformat()
        self.table.upsert_entity(fields)

    def confirm_logs(self, instance):
        self._new("logs-" + instance.vm_id, flushed=True)

    def safe_to_delete(self, registration, github):
        row = self.table.get_entity(self.pool_name, "vm-" + registration.instance.vm_id)
        if self._registration(row) != registration:
            return False
        age = (datetime.now(timezone.utc) - row.metadata["timestamp"]).total_seconds() / 60
        return registration_cleanup_allowed(
            registration, self.get_pool(), age, self.registration_timeout_minutes,
            self.jobs() if registration.runner_id is not None else (), github,
        )

    def logs_flushed(self, registration):
        try:
            receipt = self.table.get_entity(self.pool_name, "logs-" + registration.instance.vm_id)
            return receipt.get("flushed") is True or receipt.get("classification") == "provisioning_failed_timeout"
        except ResourceNotFoundError:
            return False

    def classify_log_timeout(self, registration):
        row = self.table.get_entity(self.pool_name, "vm-" + registration.instance.vm_id)
        age = datetime.now(timezone.utc) - row.metadata["timestamp"]
        if age < timedelta(minutes=5):
            return False
        self._new("logs-" + registration.instance.vm_id, flushed=False,
                  classification="provisioning_failed_timeout")
        return True

    def record_delete_intent(self, lease, registration):
        self.compare_and_set(registration, replace(registration, state="deleting"))

    def confirm_vm_deleted(self, lease, registration):
        current = self.registration_for(registration.instance)
        self.compare_and_set(current, replace(current, state="deleted"))

    def block_pool(self, lease):
        row = self._load()
        self.admission_table.update_entity(
            {"PartitionKey": self.pool_name, "RowKey": "admission", "state": "blocked"},
            etag=row.metadata["etag"], match_condition=MatchConditions.IfNotModified,
        )

    def confirm_registration_removed(self, registration):
        self.table.delete_entity(self.pool_name, "vm-" + registration.instance.vm_id,
                                 etag=registration.etag, match_condition=MatchConditions.IfNotModified)
