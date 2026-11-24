"""Admission and administrative transitions for one runner pool."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from runner_lifecycle import ReconciliationRequired, drain_confirmed


@dataclass(frozen=True)
class PoolState:
    state: str = "active"
    generation: int = 0
    suspension_requested: bool = False
    deadline: datetime | None = None
    plan_hash: str | None = None

    @property
    def accepts_jobs(self):
        return self.state == "active"

    @property
    def reaper_paused(self):
        return self.state in {"drained", "destroy-approved", "destroyed"}


def begin_drain(pool, now, timeout_minutes, *, suspend):
    if pool.state != "active" or type(timeout_minutes) is not int or timeout_minutes < 1:
        raise ReconciliationRequired("Drain requires an active pool and a positive timeout")
    return PoolState("draining", pool.generation + 1, suspend, now + timedelta(minutes=timeout_minutes))


def finish_drain(pool, observation, now, alarm):
    if pool.state != "draining":
        raise ReconciliationRequired("Pool is not draining")
    if drain_confirmed(observation):
        return replace(pool, state="drained")
    if now >= pool.deadline:
        alarm("drain_timeout")
    return pool


def approve_destroy(pool, observation, plan_hash):
    if (
        pool.state != "drained"
        or pool.suspension_requested
        or not drain_confirmed(observation)
        or len(plan_hash) != 64
        or any(c not in "0123456789abcdef" for c in plan_hash)
    ):
        raise ReconciliationRequired("Destroy requires a confirmed drain and the reviewed plan hash")
    return replace(pool, state="destroy-approved", plan_hash=plan_hash)


def record_destroyed(pool, plan_hash, resources_absent):
    if pool.state != "destroy-approved" or pool.plan_hash != plan_hash or not resources_absent:
        raise ReconciliationRequired("The matching destroy must be approved and verified")
    return replace(pool, state="destroyed")


def resume_suspended(pool):
    if pool.state != "drained" or not pool.suspension_requested:
        raise ReconciliationRequired("Resume requires a fully drained suspended pool")
    return PoolState(generation=pool.generation + 1)
