"""Job lifecycle and processing.

Concurrency model (important for operators)
-------------------------------------------
This is an **in-process** job manager. One uvicorn worker process runs the
lookups; there is no queue broker and no distributed coordination.

* At most one job is processed at a time (`_worker_slot`). Additional jobs stay
  in `queued` until the running job finishes, pauses, or is cancelled. This is
  deliberate: the upstream provider is rate limited, so running two batches in
  parallel would double the request rate and trigger HTTP 429 for both.
* Running more than one uvicorn worker (`--workers N`) would give each process
  its own task table and let two processes pick up the same job. Run a single
  worker; see README "Deployment limitations".
* A job interrupted by a restart is marked `paused` at startup and can be
  resumed without losing completed records.
"""

from __future__ import annotations

import asyncio
import logging
import time

from .client import CarrierAPIError, CarrierClient, RateLimitError
from .config import DEFAULT_REQUEST_DELAY, PROGRESS_SAVE_EVERY, RESULTS_SAVE_EVERY
from .job_store import (
    apply_counts,
    compute_counts,
    load_all_records,
    load_job,
    mc_sort_key,
    save_job,
    save_record,
    save_results,
    utc_now,
)

log = logging.getLogger("carrier.jobs")

TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})
RESUMABLE_STATUSES = frozenset({"paused", "failed", "cancelled"})
#: A finished record that resume must not re-fetch.
FINAL_LOOKUP_STATUSES = frozenset({"success", "not_found"})


class JobStateError(Exception):
    """Raised when an operation is not valid for the job's current state."""

    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


class JobManager:
    def __init__(self, client: CarrierClient):
        self.client = client
        self._tasks: dict[str, asyncio.Task] = {}
        self._worker_slot = asyncio.Semaphore(1)
        self._shutting_down = False

    # -- introspection ----------------------------------------------------- #

    def is_active(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        return task is not None and not task.done()

    @property
    def active_job_ids(self) -> list[str]:
        return [job_id for job_id in self._tasks if self.is_active(job_id)]

    # -- lifecycle --------------------------------------------------------- #

    def start(self, job: dict, *, resumed: bool = False) -> None:
        if self._shutting_down:
            raise JobStateError("Server is shutting down", status_code=503)
        if self.is_active(job["job_id"]):
            raise JobStateError("Job is already running")
        job_id = job["job_id"]
        task = asyncio.create_task(self._run(job_id, resumed=resumed), name=f"job:{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda done: self._forget(job_id, done))

    def _forget(self, job_id: str, done: asyncio.Task) -> None:
        """Drop a finished task from the table.

        Only if it is still the current entry: a job can be resumed before the
        previous task's callback runs, and an unconditional pop would evict the
        new task and make the manager believe nothing is running.
        """
        if self._tasks.get(job_id) is done:
            self._tasks.pop(job_id, None)

    def cancel(self, job_id: str) -> bool:
        """Request cancellation. Returns False when nothing was running."""
        task = self._tasks.get(job_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def shutdown(self) -> None:
        self._shutting_down = True
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def wait_idle(self, timeout: float = 5.0) -> None:
        """Test helper: wait for all in-flight jobs to settle."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.active_job_ids:
                return
            await asyncio.sleep(0.01)

    # -- worker ------------------------------------------------------------ #

    async def _run(self, job_id: str, *, resumed: bool) -> None:
        # Wait for the single worker slot before claiming the job, so queued
        # jobs genuinely stay "queued" instead of racing each other.
        try:
            await self._worker_slot.acquire()
        except asyncio.CancelledError:
            self._mark_cancelled(job_id, never_started=True)
            raise

        try:
            await self._process(job_id, resumed=resumed)
        except asyncio.CancelledError:
            self._mark_cancelled(job_id)
            raise
        except Exception as exc:  # noqa: BLE001 - a job must never take the server down
            log.exception("job_crashed", extra={"job_id": job_id})
            self._mark_failed(job_id, exc)
        finally:
            self._worker_slot.release()

    async def _process(self, job_id: str, *, resumed: bool) -> None:
        job = load_job(job_id)
        if not job:
            log.warning("job_missing", extra={"job_id": job_id})
            return

        start_mc = int(job["start_mc"])
        end_mc = int(job["end_mc"])
        delay = float(job.get("request_delay_seconds", DEFAULT_REQUEST_DELAY))

        # Reconcile from durable record files once, then maintain incrementally.
        counts = compute_counts(load_all_records(job_id))
        apply_counts(job, counts)

        job["status"] = "running"
        job["started_at"] = job.get("started_at") or utc_now()
        if resumed:
            job["resumed_at"] = utc_now()
        job["updated_at"] = utc_now()
        job.pop("error", None)
        job.pop("paused_reason", None)
        job.pop("paused_at", None)
        await save_job(job)
        log.info(
            "job_started",
            extra={"job_id": job_id, "range": f"{start_mc}-{end_mc}",
                   "resumed": resumed, "processed": counts["processed"]},
        )

        done_mcs = {
            str(record.get("mc_number"))
            for record in load_all_records(job_id)
            if record.get("lookup_status") in FINAL_LOOKUP_STATUSES
        }

        since_progress = 0
        since_results = 0
        records_written = counts["processed"]

        for mc_int in range(start_mc, end_mc + 1):
            mc = str(mc_int)
            if mc in done_mcs:
                continue

            job["current_mc"] = mc_int
            record = await self._lookup_record(job, mc, delay)

            await save_record(job_id, record)
            records_written += 1
            self._bump_counts(job, record)
            job["updated_at"] = utc_now()
            job["current_mc"] = mc_int
            since_progress += 1
            since_results += 1

            if record.get("lookup_status") == "rate_limited":
                job["status"] = "paused"
                job["paused_at"] = utc_now()
                job["paused_reason"] = (
                    "CarrierCHK kept returning HTTP 429 after the configured retries. "
                    "Completed records are saved; resume later to retry this MC number."
                )
                job["next_mc"] = mc_int
                await save_job(job)
                await save_results(job_id, load_all_records(job_id))
                log.warning(
                    "job_paused",
                    extra={"job_id": job_id, "reason": "rate_limited", "mc": mc,
                           "processed": job.get("processed")},
                )
                return

            if since_progress >= PROGRESS_SAVE_EVERY:
                await save_job(job)
                since_progress = 0
            if since_results >= RESULTS_SAVE_EVERY:
                await save_results(job_id, load_all_records(job_id))
                since_results = 0

            if mc_int < end_mc and delay > 0:
                await asyncio.sleep(delay)

        apply_counts(job, compute_counts(load_all_records(job_id)))
        job["status"] = "completed"
        job["next_mc"] = None
        job["current_mc"] = end_mc
        job["finished_at"] = utc_now()
        job["updated_at"] = utc_now()
        job.pop("paused_reason", None)
        job.pop("paused_at", None)
        await save_job(job)
        await save_results(job_id, load_all_records(job_id))
        log.info(
            "job_completed",
            extra={"job_id": job_id, "processed": job.get("processed"),
                   "successful": job.get("successful"), "not_found": job.get("not_found"),
                   "failed": job.get("failed")},
        )

    async def _lookup_record(self, job: dict, mc: str, delay: float) -> dict:
        try:
            return await self.client.lookup(mc)
        except RateLimitError as exc:
            return _error_record(mc, exc, status="rate_limited")
        except CarrierAPIError as exc:
            log.warning("lookup_failed", extra={"job_id": job.get("job_id"), "mc": mc,
                                                "kind": exc.kind, "http_status": exc.status_code})
            return _error_record(mc, exc, status="error")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one bad MC must not kill the job
            log.exception("lookup_unexpected_error", extra={"job_id": job.get("job_id"), "mc": mc})
            return {
                "mc_number": mc,
                "lookup_status": "error",
                "error": f"Unexpected {type(exc).__name__} while looking up this MC number.",
                "error_type": "internal_error",
                "retryable": True,
                "source": "carrierchk.com",
            }

    @staticmethod
    def _bump_counts(job: dict, record: dict) -> None:
        """Increment counters for one record (O(1) instead of recomputing)."""
        job["processed"] = int(job.get("processed", 0)) + 1
        status = record.get("lookup_status")
        if status == "success":
            job["successful"] = int(job.get("successful", 0)) + 1
        elif status == "not_found":
            job["not_found"] = int(job.get("not_found", 0)) + 1
        elif status == "rate_limited":
            job["rate_limited"] = int(job.get("rate_limited", 0)) + 1
            job["failed"] = int(job.get("failed", 0)) + 1
        elif status == "error":
            job["failed"] = int(job.get("failed", 0)) + 1

    # -- terminal transitions ---------------------------------------------- #

    def _mark_cancelled(self, job_id: str, *, never_started: bool = False) -> None:
        job = load_job(job_id)
        if not job or job.get("status") in TERMINAL_STATUSES:
            return
        apply_counts(job, compute_counts(load_all_records(job_id)))
        job["status"] = "cancelled"
        job["cancelled_at"] = utc_now()
        job["updated_at"] = utc_now()
        job.pop("paused_reason", None)
        job.pop("paused_at", None)
        try:
            from .job_store import save_job_sync

            save_job_sync(job)
        except Exception:  # noqa: BLE001 - shutdown path, never raise
            log.exception("job_cancel_persist_failed", extra={"job_id": job_id})
        log.info("job_cancelled", extra={"job_id": job_id, "never_started": never_started})

    def _mark_failed(self, job_id: str, exc: BaseException) -> None:
        job = load_job(job_id)
        if not job:
            return
        apply_counts(job, compute_counts(load_all_records(job_id)))
        job["status"] = "failed"
        job["error"] = (
            "The job stopped because of an internal error. Completed records are saved; "
            "resume the job to continue."
        )
        job["error_detail"] = f"{type(exc).__name__}: {exc}"
        job["finished_at"] = utc_now()
        job["updated_at"] = utc_now()
        try:
            from .job_store import save_job_sync

            save_job_sync(job)
        except Exception:  # noqa: BLE001
            log.exception("job_failure_persist_failed", extra={"job_id": job_id})
        log.error("job_failed", extra={"job_id": job_id, "error": type(exc).__name__})


def _error_record(mc: str, exc: CarrierAPIError, *, status: str) -> dict:
    return {
        "mc_number": mc,
        "lookup_status": status,
        "error": exc.user_message,
        "error_detail": str(exc),
        "error_type": exc.kind,
        "http_status": exc.status_code,
        "retryable": exc.retryable,
        "source": "carrierchk.com",
    }


def sort_records(records: list[dict]) -> list[dict]:
    return sorted(records, key=mc_sort_key)
