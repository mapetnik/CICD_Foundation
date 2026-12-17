"""Webhook ingress for the runner pool. Deploy with a storage-only identity."""

import json
import logging
import os
from datetime import datetime, timezone
from functools import lru_cache
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import UUID

import azure.functions as func
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, AzureError
from azure.data.tables import TableClient
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobClient
from azure.storage.queue import QueueClient
import jwt
import requests

from attestation import signed_imds_claims, verify_entra_token, verify_instance_claims
from azure_runtime import AzureVMSS, RuntimeStore
from administration import observe_drain, request_drain
from control import bootstrap_runner, reconcile_receipt, replay_outbox, scale_from_jobs
from github_api import GithubRunnerAPI, InstallationToken
from reaper import reap
from pool_state import resume_suspended
from runner_lifecycle import DrainObservation, receive_webhook, ReconciliationRequired


app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


class Receipts:
    def __init__(self, table):
        self.table = table

    def create_if_absent(self, delivery, fields):
        try:
            self.table.create_entity({"PartitionKey": "github", "RowKey": delivery, **fields})
        except ResourceExistsError:
            existing = self.table.get_entity("github", delivery)
            if existing["body_hash"] != fields["body_hash"]:
                raise ValueError("Conflicting webhook delivery ID")


class WakeQueue:
    def __init__(self, queue):
        self.queue = queue

    def wake(self, delivery):
        self.queue.send_message(delivery)


@lru_cache(maxsize=1)
def storage():
    credential = ManagedIdentityCredential()
    return (
        Receipts(TableClient(
            endpoint=os.environ["RUNNER_TABLE_ENDPOINT"],
            table_name=os.environ["RUNNER_RECEIPT_TABLE"],
            credential=credential,
        )),
        WakeQueue(QueueClient(
            account_url=os.environ["RUNNER_QUEUE_ENDPOINT"],
            queue_name=os.environ["RUNNER_WORK_QUEUE"],
            credential=credential,
        )),
    )


@app.route(route="github/workflow-job", methods=["POST"])
def webhook(request: func.HttpRequest) -> func.HttpResponse:
    if os.environ.get("RUNNER_SERVICE_ROLE", "ingress") != "ingress":
        return func.HttpResponse(status_code=404)
    receipts, queue = storage()
    try:
        status = receive_webhook(
            os.environ["RUNNER_WEBHOOK_SECRET"].encode("utf-8"),
            request.headers,
            request.get_body(),
            int(os.environ["RUNNER_REPOSITORY_ID"]),
            int(os.environ["RUNNER_INSTALLATION_ID"]),
            receipts,
            queue,
            secondary_secret=os.environ.get("RUNNER_WEBHOOK_SECONDARY_SECRET", "").encode("utf-8"),
        )
    except AzureError:
        logging.warning(json.dumps({
            "pool": os.environ.get("RUNNER_POOL"),
            "event": "webhook_storage_failed",
        }))
        status = 503
    except ValueError:
        status = 400
    return func.HttpResponse(status_code=status)


@lru_cache(maxsize=1)
def clients():
    credential = ManagedIdentityCredential()
    receipts, queue = storage()
    lease = BlobClient.from_blob_url(os.environ["RUNNER_POOL_LEASE_URL"], credential=credential)
    admission = TableClient.from_table_url(os.environ["RUNNER_ADMIN_STATE_TABLE_URL"], credential=credential)
    store = RuntimeStore(receipts.table, lease, os.environ["RUNNER_POOL"], admission_table=admission,
                         registration_timeout_minutes=int(os.environ.get("RUNNER_REGISTRATION_TIMEOUT_MINUTES", "15")))
    azure = AzureVMSS(credential, os.environ["RUNNER_VMSS_ID"])
    github = GithubRunnerAPI(
        os.environ["RUNNER_GITHUB_ORG"], os.environ["RUNNER_GITHUB_REPOSITORY"],
        os.environ["RUNNER_GROUP_ID"], InstallationToken(
            os.environ["RUNNER_GITHUB_APP_ID"], os.environ["RUNNER_INSTALLATION_ID"],
            os.environ["RUNNER_GITHUB_APP_KEY"], os.environ.get("RUNNER_GITHUB_APP_SECONDARY_KEY"),
        ), pool_label=os.environ["RUNNER_POOL_LABEL"],
    )
    settings = SimpleNamespace(
        tenant_id=os.environ["RUNNER_TENANT_ID"],
        audience=os.environ["RUNNER_CONTROL_AUDIENCE"],
        principal_id=os.environ["RUNNER_VM_PRINCIPAL_ID"],
        subscription_id=os.environ["RUNNER_VMSS_ID"].split("/")[2],
        imds_signer_bundle=os.environ["RUNNER_IMDS_SIGNER_BUNDLE"],
    )
    return store, azure, github, settings, credential, queue


def emit(event, **fields):
    logging.info(json.dumps({"pool": os.environ["RUNNER_POOL"], "event": event, **fields}))


def bootstrap_http(request, action):
    if os.environ.get("RUNNER_SERVICE_ROLE") != "control":
        return func.HttpResponse(status_code=404)
    try:
        if len(request.get_body()) > 262144:
            return func.HttpResponse(status_code=413)
        token = request.headers.get("Authorization", "")
        if not token.startswith("Bearer "):
            return func.HttpResponse(status_code=401)
        body = request.get_json()
        body["token"] = token.removeprefix("Bearer ")
        store, azure, github, settings, credential, _ = clients()
        now = datetime.now(timezone.utc)
        if action == "jit":
            response = {"encoded_jit_config": bootstrap_runner(body, settings, store, azure, github, now)}
            emit("registered")
        elif action == "challenge":
            verify_entra_token(body["token"], settings.tenant_id, settings.audience, settings.principal_id)
            vm_id = UUID(body["vm_id"])
            with store.pool_lease() as require_current:
                instance = next(i for i in azure.instances() if UUID(i.vm_id) == vm_id)
                try:
                    store.registration_for(instance)
                except ResourceNotFoundError:
                    pool = store.get_pool()
                    if not pool.accepts_jobs:
                        raise PermissionError("Pool is not admitting runners")
                    require_current()
                    store.reserve(instance, pool.generation)
                response = store.new_challenge(instance)
        else:
            verify_entra_token(body["token"], settings.tenant_id, settings.audience, settings.principal_id)
            claims = signed_imds_claims(body["document"], settings.imds_signer_bundle)
            with store.pool_lease() as require_current:
                challenge = store.get_challenge(body["challenge_id"])
                instance = azure.get_instance(challenge.instance_id)
                verify_instance_claims(claims, challenge, instance, settings.subscription_id, now)
                store.registration_for(instance)
                if not store.consume_challenge(challenge):
                    raise PermissionError("IMDS challenge was already used")
                url = os.environ["RUNNER_LOGS_INGESTION_URL"]
                target = urlsplit(url)
                if target.scheme != "https" or not target.hostname or not target.hostname.endswith(".ingest.monitor.azure.com"):
                    raise ValueError("Invalid Logs Ingestion endpoint")
                result = requests.post(url, json=[{
                    "TimeGenerated": now.isoformat(), "VmId": instance.vm_id,
                    "Pool": os.environ["RUNNER_POOL"], "Message": str(body["diagnostics"])[:65536],
                }], headers={"Authorization": "Bearer " + credential.get_token(
                    "https://monitor.azure.com/.default"
                ).token}, timeout=20, allow_redirects=False)
                if result.status_code != 204:
                    raise ReconciliationRequired("Logs Ingestion did not acknowledge delivery")
                require_current()
                store.confirm_logs(instance)
                response = {"flushed": True}
        return func.HttpResponse(json.dumps(response), mimetype="application/json",
                                 headers={"Cache-Control": "no-store"})
    except (PermissionError, jwt.InvalidTokenError, StopIteration):
        return func.HttpResponse(status_code=403)
    except (KeyError, ValueError, TypeError):
        return func.HttpResponse(status_code=400)
    except Exception:
        emit("bootstrap_failed")
        return func.HttpResponse(status_code=503)


@app.route(route="bootstrap/{action}", methods=["POST"])
def private_bootstrap(request: func.HttpRequest) -> func.HttpResponse:
    action = request.route_params.get("action")
    if action not in {"challenge", "jit", "logs"}:
        return func.HttpResponse(status_code=404)
    return bootstrap_http(request, action)


@app.route(route="admin/{action}", methods=["POST"])
def admin_pool(request: func.HttpRequest) -> func.HttpResponse:
    if os.environ.get("RUNNER_SERVICE_ROLE") != "control":
        return func.HttpResponse(status_code=404)
    try:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return func.HttpResponse(status_code=401)
        store, azure, github, settings, _, _ = clients()
        verify_entra_token(auth.removeprefix("Bearer "), settings.tenant_id, settings.audience,
                           os.environ["RUNNER_ADMIN_PRINCIPAL_ID"])
        action = request.route_params["action"]
        now = lambda: datetime.now(timezone.utc)
        if action in {"drain", "suspend"}:
            state = request_drain(store, now, int(os.environ["RUNNER_DRAIN_TIMEOUT_MINUTES"]),
                                  suspend=action == "suspend")
        elif action == "observe":
            def observe():
                capacity, instances = azure.snapshot()
                jobs = [github.get_job(row["job_id"]) for row in store.jobs() if row["status"] == "in_progress"]
                for job in jobs:
                    store.apply_job(job)
                return DrainObservation(
                    capacity, len(instances), int(not azure.provisioning_idle()), True,
                    sum(job["status"] != "completed" for job in jobs),
                    github.group_runner_count(),
                )
            state = observe_drain(store, observe, now, emit)
        elif action == "resume":
            state = store.transition(resume_suspended)
        else:
            return func.HttpResponse(status_code=404)
        return func.HttpResponse(json.dumps({"state": state.state, "generation": state.generation}),
                                 mimetype="application/json", headers={"Cache-Control": "no-store"})
    except (PermissionError, jwt.InvalidTokenError):
        return func.HttpResponse(status_code=403)
    except Exception:
        emit("administration_failed")
        return func.HttpResponse(status_code=503)


@app.queue_trigger(arg_name="message", queue_name="%RUNNER_WORK_QUEUE%", connection="AzureWebJobsStorage")
def consume_receipt(message: func.QueueMessage):
    if os.environ.get("RUNNER_SERVICE_ROLE") != "control":
        raise RuntimeError("Queue trigger is restricted to Control")
    store, azure, github, _, _, _ = clients()
    job = reconcile_receipt(message.get_body().decode("utf-8"), store, github)
    if job and job["status"] == "completed" and job.get("started_at") and job.get("completed_at"):
        start = datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
        emit("job_completed", job_id=job["id"], duration_seconds=max(0, (end - start).total_seconds()))
    snapshot = scale_from_jobs(store, azure, github, int(os.environ["RUNNER_MAX_INSTANCES"]),
                                   int(os.environ.get("RUNNER_JOB_QUEUE_TIMEOUT_MINUTES", "15")))
    if snapshot is not None:
        emit("pool_snapshot", **snapshot)


@app.timer_trigger(arg_name="timer", schedule="0 */2 * * * *")
def reconcile_pool(timer: func.TimerRequest):
    role = os.environ.get("RUNNER_SERVICE_ROLE")
    if role not in {"control", "reaper"}:
        return
    store, azure, github, _, _, queue = clients()
    if role == "control":
        replay_outbox(store, queue)
        snapshot = scale_from_jobs(store, azure, github, int(os.environ["RUNNER_MAX_INSTANCES"]),
                                   int(os.environ.get("RUNNER_JOB_QUEUE_TIMEOUT_MINUTES", "15")))
        if snapshot is not None:
            emit("pool_snapshot", **snapshot)
    else:
        reap(store, azure, github, emit)
