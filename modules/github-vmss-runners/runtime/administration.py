"""Administrative pool transitions, separate from normal deployment jobs."""

import hashlib

from pool_state import approve_destroy, begin_drain, finish_drain, record_destroyed
from runner_lifecycle import ReconciliationRequired, drain_confirmed


def request_drain(store, clock, timeout_minutes, *, suspend):
    return store.transition(lambda state: begin_drain(state, clock(), timeout_minutes, suspend=suspend))


def observe_drain(store, observe, clock, alarm):
    return store.transition(lambda state: finish_drain(state, observe(), clock(), alarm))


def plan_digest(saved_plan):
    saved_plan.seek(0)
    digest = hashlib.file_digest(saved_plan, "sha256").hexdigest()
    saved_plan.seek(0)
    return digest


def authorize_destroy(store, observe, saved_plan):
    digest = plan_digest(saved_plan)
    return store.transition(lambda state: approve_destroy(state, observe(), digest))


def execute_destroy(store, observe, saved_plan, destroy, verify_absence):
    digest = plan_digest(saved_plan)
    def apply_if_authorized(state):
        if state.state != "destroy-approved" or state.plan_hash != digest or not drain_confirmed(observe()):
            raise ReconciliationRequired("Saved plan approval or current drain could not be verified")
        destroy(saved_plan)
        return record_destroyed(state, digest, verify_absence())

    return store.transition(apply_if_authorized)
