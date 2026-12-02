"""Durable runner admission state shared by operators, Control, and Reaper."""

from datetime import datetime

from azure.core import MatchConditions
from azure.data.tables import UpdateMode

from pool_lease import pool_lease
from pool_state import PoolState


class PoolStore:
    def __init__(self, table, lease_blob, pool_name, admission_table=None):
        self.table = table
        self.admission_table = table if admission_table is None else admission_table
        self.lease_blob = lease_blob
        self.pool_name = pool_name

    def pool_lease(self):
        return pool_lease(self.lease_blob)

    def _load(self):
        return self.admission_table.get_entity(self.pool_name, "admission")

    @staticmethod
    def _decode(entity):
        return PoolState(
            state=entity["state"],
            generation=entity["generation"],
            suspension_requested=entity["suspension_requested"],
            deadline=datetime.fromisoformat(entity["deadline"]) if "deadline" in entity else None,
            plan_hash=entity.get("plan_hash"),
        )

    def get_pool(self):
        return self._decode(self._load())

    def admits(self, generation):
        pool = self.get_pool()
        return pool.accepts_jobs and pool.generation == generation

    def transition(self, change):
        with self.pool_lease() as require_current:
            current = self._load()
            prior = self._decode(current)
            require_current()
            updated = change(prior)
            if updated == prior:
                return prior
            entity = {
                "PartitionKey": self.pool_name,
                "RowKey": "admission",
                "state": updated.state,
                "generation": updated.generation,
                "suspension_requested": updated.suspension_requested,
            }
            if updated.deadline:
                entity["deadline"] = updated.deadline.isoformat()
            if updated.plan_hash:
                entity["plan_hash"] = updated.plan_hash
            require_current()
            self.admission_table.update_entity(
                entity,
                mode=UpdateMode.REPLACE,
                etag=current.metadata["etag"],
                match_condition=MatchConditions.IfNotModified,
            )
            return updated
