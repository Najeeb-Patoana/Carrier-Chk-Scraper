from __future__ import annotations

import asyncio
import json
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .client import CarrierAPIError, CarrierClient, RateLimitError
from .config import (
    OUTPUT_DIR, MAX_JOB_SIZE, PROGRESS_SAVE_EVERY, RESULTS_SAVE_EVERY,
    DEFAULT_REQUEST_DELAY,
)
from .job_store import (
    job_dir, save_job, save_record, save_results, load_job, load_results,
    load_all_records, load_record, write_json,
)
from .schemas import LookupRequest, BatchRequest, JobAccepted


client = CarrierClient()
active_tasks: dict[str, asyncio.Task] = {}


def now():
    return datetime.now(timezone.utc).isoformat()


def _valid_job_id(job_id: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{32}", job_id))


def _get_job_or_404(job_id: str):
    if not _valid_job_id(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _job_counts(records: list[dict]) -> dict:
    successful = sum(r.get("lookup_status") == "success" for r in records)
    not_found = sum(r.get("lookup_status") == "not_found" for r in records)
    rate_limited = sum(r.get("lookup_status") == "rate_limited" for r in records)
    failed = sum(r.get("lookup_status") in {"error", "rate_limited"} for r in records)
    processed = len({str(r.get("mc_number")) for r in records if r.get("mc_number") is not None})
    return {
        "processed": processed,
        "successful": successful,
        "not_found": not_found,
        "failed": failed,
        "rate_limited": rate_limited,
    }


async def process_job(job_id: str):
    job = load_job(job_id)
    if not job:
        active_tasks.pop(job_id, None)
        return

    start_mc = int(job["start_mc"])
    end_mc = int(job["end_mc"])
    delay = float(job.get("request_delay_seconds", DEFAULT_REQUEST_DELAY))
    records = load_all_records(job_id)
    records_by_mc = {str(r.get("mc_number")): r for r in records if r.get("mc_number") is not None}
    job["status"] = "running"
    job["started_at"] = job.get("started_at") or now()
    job["resumed_at"] = now() if job.get("resume_count", 0) else job.get("resumed_at")
    job.pop("error", None)
    job.pop("paused_reason", None)
    save_job(job)

    try:
        since_progress_save = 0
        since_results_save = 0
        for mc_int in range(start_mc, end_mc + 1):
            mc = str(mc_int)
            existing = records_by_mc.get(mc)
            # Successful and genuinely not-found results are immutable for resume.
            # Error/rate-limited records are retried and overwritten.
            if existing and existing.get("lookup_status") in {"success", "not_found"}:
                continue

            job["current_mc"] = mc_int
            try:
                record = await client.lookup(mc)
            except RateLimitError as exc:
                record = {
                    "mc_number": mc,
                    "lookup_status": "rate_limited",
                    "error": str(exc),
                    "error_type": exc.kind,
                    "http_status": exc.status_code,
                    "retryable": True,
                    "source": "carrierchk.com",
                }
                save_record(job_id, record)
                records_by_mc[mc] = record
                records = list(records_by_mc.values())
                counts = _job_counts(records)
                job.update(counts)
                job["status"] = "paused"
                job["paused_at"] = now()
                job["paused_reason"] = "CarrierCHK continued returning HTTP 429 after configured retries. Resume later to retry this MC number."
                job["next_mc"] = mc_int
                job["updated_at"] = now()
                save_job(job)
                save_results(job_id, sorted(records, key=lambda r: int(r.get("mc_number", 0))))
                return
            except CarrierAPIError as exc:
                record = {
                    "mc_number": mc,
                    "lookup_status": "error",
                    "error": str(exc),
                    "error_type": exc.kind,
                    "http_status": exc.status_code,
                    "retryable": exc.retryable,
                    "source": "carrierchk.com",
                }
            except Exception as exc:
                record = {
                    "mc_number": mc,
                    "lookup_status": "error",
                    "error": f"Unexpected {type(exc).__name__}: {exc}",
                    "error_type": "internal_error",
                    "source": "carrierchk.com",
                }

            save_record(job_id, record)
            records_by_mc[mc] = record
            records = list(records_by_mc.values())
            since_progress_save += 1
            since_results_save += 1
            job.update(_job_counts(records))
            job["updated_at"] = now()
            job["current_mc"] = mc_int

            if since_progress_save >= PROGRESS_SAVE_EVERY:
                save_job(job)
                since_progress_save = 0
            if since_results_save >= RESULTS_SAVE_EVERY:
                save_results(job_id, sorted(records, key=lambda r: int(r.get("mc_number", 0))))
                since_results_save = 0

            if mc_int < end_mc and delay > 0:
                await asyncio.sleep(delay)

        records = list(records_by_mc.values())
        job.update(_job_counts(records))
        job["status"] = "completed"
        job["next_mc"] = None
        job["finished_at"] = now()
        job["updated_at"] = now()
        job.pop("paused_reason", None)
        save_job(job)
        save_results(job_id, sorted(records, key=lambda r: int(r.get("mc_number", 0))))

    except asyncio.CancelledError:
        records = load_all_records(job_id)
        job.update(_job_counts(records))
        job["status"] = "cancelled"
        job["cancelled_at"] = now()
        job["updated_at"] = now()
        save_job(job)
        save_results(job_id, records)
        raise
    except Exception as exc:
        job["status"] = "failed"
        job["error"] = f"{type(exc).__name__}: {exc}"
        job["finished_at"] = now()
        save_job(job)
        save_results(job_id, load_all_records(job_id))
    finally:
        active_tasks.pop(job_id, None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    await client.start()
    # Jobs marked running when the process died are recoverable via Resume.
    jobs_root = OUTPUT_DIR / "jobs"
    if jobs_root.exists():
        for path in jobs_root.glob("*/job.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                if job.get("status") in {"running", "queued"}:
                    job["status"] = "paused"
                    job["paused_at"] = now()
                    job["paused_reason"] = "Backend restarted while this job was active. Resume to continue from saved records."
                    records = load_all_records(job["job_id"])
                    job.update(_job_counts(records))
                    save_job(job)
                    save_results(job["job_id"], records)
            except (OSError, ValueError, KeyError):
                continue
    try:
        yield
    finally:
        for task in list(active_tasks.values()):
            task.cancel()
        if active_tasks:
            await asyncio.gather(*active_tasks.values(), return_exceptions=True)
        await client.close()


app = FastAPI(
    title="Carrier Lookup CRM API",
    description="Batch MC-number lookup using the CarrierCHK carrier endpoint.",
    version="1.1.0",
    lifespan=lifespan,
)


@app.get("/")
async def root():
    return {
        "name": "Carrier Lookup CRM API",
        "status": "online",
        "docs": "/docs",
        "max_job_size": MAX_JOB_SIZE,
        "max_batch_size": MAX_JOB_SIZE,
        "default_request_delay_seconds": DEFAULT_REQUEST_DELAY,
        "storage": "JSON files",
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": now(), "carrier_client_ready": client._client is not None}


@app.post("/api/lookup")
async def lookup_one(request: LookupRequest):
    mc = request.mc_number.strip().upper().removeprefix("MC").strip()
    if not mc.isdigit():
        raise HTTPException(status_code=422, detail="MC number must contain digits only")
    try:
        return await client.lookup(mc)
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except CarrierAPIError as exc:
        raise HTTPException(status_code=502, detail={"message": str(exc), "kind": exc.kind, "http_status": exc.status_code}) from exc


@app.post("/api/jobs", response_model=JobAccepted, status_code=202)
async def create_job(request: BatchRequest):
    total = request.end_mc - request.start_mc + 1
    if total > MAX_JOB_SIZE:
        raise HTTPException(status_code=422, detail=f"Maximum job size is {MAX_JOB_SIZE:,} MC numbers")
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id, "start_mc": request.start_mc, "end_mc": request.end_mc,
        "total": total, "processed": 0, "successful": 0, "not_found": 0,
        "failed": 0, "rate_limited": 0, "status": "queued",
        "request_delay_seconds": request.request_delay_seconds,
        "created_at": now(), "resume_count": 0,
    }
    save_job(job)
    task = asyncio.create_task(process_job(job_id))
    active_tasks[job_id] = task
    return JobAccepted(job_id=job_id, start_mc=request.start_mc, end_mc=request.end_mc, total=total, status="queued")


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    job = _get_job_or_404(job_id)
    # Reconcile counters from durable per-MC files for accurate dashboard progress.
    records = load_all_records(job_id)
    job.update(_job_counts(records))
    return job


@app.get("/api/jobs/{job_id}/results")
async def get_job_results(job_id: str):
    job = _get_job_or_404(job_id)
    records = load_results(job_id)
    return {"job_id": job_id, "status": job["status"], "count": len(records), "results": records}


@app.get("/api/jobs/{job_id}/download")
async def download_job_results(job_id: str):
    job = _get_job_or_404(job_id)
    path = job_dir(job_id) / "results.json"
    save_results(job_id, load_results(job_id))
    return FileResponse(path, media_type="application/json", filename=f"carrierchk_mc_{job['start_mc']}_{job['end_mc']}.json")


@app.post("/api/jobs/{job_id}/resume", response_model=JobAccepted, status_code=202)
async def resume_job(job_id: str):
    job = _get_job_or_404(job_id)
    if job.get("status") == "running" or (job_id in active_tasks and not active_tasks[job_id].done()):
        raise HTTPException(status_code=409, detail="Job is already running")
    if job.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Completed jobs cannot be resumed")
    job["status"] = "queued"
    job["resume_count"] = int(job.get("resume_count", 0)) + 1
    job["updated_at"] = now()
    save_job(job)
    task = asyncio.create_task(process_job(job_id))
    active_tasks[job_id] = task
    return JobAccepted(job_id=job_id, start_mc=job["start_mc"], end_mc=job["end_mc"], total=job["total"], status="queued")


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    job = _get_job_or_404(job_id)
    task = active_tasks.get(job_id)
    if not task or task.done():
        if job.get("status") in {"completed", "cancelled", "failed"}:
            raise HTTPException(status_code=409, detail=f"Job is already {job.get('status')}")
        job["status"] = "cancelled"
        job["cancelled_at"] = now()
        save_job(job)
        return {"job_id": job_id, "status": "cancelled"}
    task.cancel()
    return {"job_id": job_id, "status": "cancelling"}


@app.get("/api/jobs")
async def list_jobs():
    root = OUTPUT_DIR / "jobs"
    if not root.exists():
        return {"jobs": []}
    jobs = []
    for path in sorted(root.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            records = load_all_records(job["job_id"])
            job.update(_job_counts(records))
            jobs.append(job)
        except (OSError, ValueError, KeyError):
            continue
    return {"jobs": jobs}
