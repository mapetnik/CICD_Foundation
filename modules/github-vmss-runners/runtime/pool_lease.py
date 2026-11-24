"""Renew a finite Azure Blob lease for the duration of a pool operation."""

from contextlib import contextmanager
from threading import Event, Thread

from runner_lifecycle import ReconciliationRequired


@contextmanager
def pool_lease(blob):
    lease = blob.acquire_lease(lease_duration=60)
    stopped = Event()
    lost = Event()

    def renew():
        while not stopped.wait(15):
            try:
                lease.renew()
            except Exception:
                lost.set()
                return

    def require_current():
        if lost.is_set():
            raise ReconciliationRequired("Pool lease lost")
        # Renew synchronously before an irreversible request. Azure must
        # still recognize this lease ID, even if the watchdog has not run.
        lease.renew()

    watchdog = Thread(target=renew, daemon=True)
    watchdog.start()
    try:
        yield require_current
    finally:
        stopped.set()
        watchdog.join()
        if not lost.is_set():
            lease.release()
