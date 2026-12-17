"""Reconcile independent Azure and GitHub inventory before requesting cleanup."""

from time import monotonic

from runner_lifecycle import delete_instance


def reap(store, azure, github, emit):
    if store.get_pool().reaper_paused:
        return
    capacity, instances = azure.snapshot()
    emit("vmss_inventory_sample", observed_instances=len(instances))
    if capacity != len(instances):
        emit("pool_inventory_failed")
        return
    registrations = store.list_registrations()
    known = {registration.instance for registration in registrations}
    for orphan in instances - known:
        emit("orphan_detected", instance_id=orphan.instance_id)
    for registration in registrations:
        if registration.instance in instances:
            if registration.runner_id is not None and not store.logs_flushed(registration):
                with store.pool_lease() as require_current:
                    if (store.safe_to_delete(registration, github)
                        and azure.provisioning_failed(registration.instance)):
                        require_current()
                        if store.classify_log_timeout(registration):
                            emit("log_flush_timeout_failed", instance_id=registration.instance.instance_id)
            start = monotonic()
            if delete_instance(registration, store, azure, github):
                emit("instance_deleted", instance_id=registration.instance.instance_id,
                     duration_seconds=monotonic() - start)
        elif registration.runner_id is not None or registration.state == "deleted":
            with store.pool_lease() as require_current:
                current_capacity, current = azure.snapshot()
                if (current_capacity != len(current) or registration.instance in current
                        or not store.safe_to_delete(registration, github)):
                    continue
                require_current()
                if registration.runner_id is not None:
                    github.delete_runner_if_present(registration.runner_id)
                store.confirm_registration_removed(registration)
