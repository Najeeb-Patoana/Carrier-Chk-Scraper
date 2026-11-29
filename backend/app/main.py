from __future__ import annotations

import logging
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .client import CarrierAPIError, CarrierClient, RateLimitError
from .config import (
    API_TOKEN,
    CORS_ORIGINS,
    DEFAULT_REQUEST_DELAY,
    MAX_JOB_SIZE,
    MAX_REQUEST_BODY_BYTES,
    OUTPUT_DIR,
)
from .jobs import RESUMABLE_STATUSES, TERMINAL_STATUSES, JobManager, JobStateError, sort_records
from .job_store import (
    apply_counts,
    compute_counts,
    is_valid_job_id,
    job_dir,
    load_all_jobs,
    load_all_records,
    load_job,
    load_results,
    save_job,
    save_results,
    utc_now,
)
from .logging_config import configure_logging
from .schemas import BatchRequest, JobAccepted, LookupRequest

configure_logging()
log = logging.getLogger("carrier.api")

client = CarrierClient()
manager = JobManager(client)

MC_DIGITS_RE = re.compile(r"\d{1,10}")


# --------------------------------------------------------------------------- #
# Middleware
# --------------------------------------------------------------------------- #

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Conservative security headers for a JSON API + static frontend."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "no-referrer")
        headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if request.url.path.startswith("/api") or request.url.path == "/health":
            headers.setdefault("Cache-Control", "no-store")
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized bodies before they reach the JSON parser."""

    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > MAX_REQUEST_BODY_BYTES:
                return JSONResponse(
                    {"detail": "Request body is too large."}, status_code=413
                )
        return await call_next(request)


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #

async def require_api_token(authorization: str | None = Header(default=None)) -> None:
    """Optional shared-secret protection.

    When CARRIER_API_TOKEN is unset the API stays open, which is only suitable
    for localhost or a trusted private network. Set the variable before exposing
    the service to anything else.
    """
    if not API_TOKEN:
        return
    expected = f"Bearer {API_TOKEN}"
    import hmac

    if not authorization or not hmac.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #

def _mark_interrupted_jobs() -> int:
    """Jobs left running/queued by a previous process become resumable."""
    recovered = 0
    for job in load_all_jobs():
        if job.get("status") not in {"running", "queued"}:
            continue
        apply_counts(job, compute_counts(load_all_records(job["job_id"])))
        job["status"] = "paused"
        job["paused_at"] = utc_now()
        job["paused_reason"] = (
            "The backend restarted while this job was active. "
            "Resume to continue from the records already saved."
        )
        job["updated_at"] = utc_now()
        try:
            from .job_store import save_job_sync

            save_job_sync(job)
        except OSError:
            log.exception("startup_recovery_failed", extra={"job_id": job.get("job_id")})
            continue
        recovered += 1
        log.info("job_recovered", extra={"job_id": job.get("job_id"),
                                         "processed": job.get("processed")})
    return recovered


@asynccontextmanager
async def lifespan(app: FastAPI):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    await client.start()
    _mark_interrupted_jobs()
    log.info("startup", extra={"output_dir": str(OUTPUT_DIR), "max_job_size": MAX_JOB_SIZE,
                               "auth_enabled": bool(API_TOKEN)})
    try:
        yield
    finally:
        log.info("shutdown_begin", extra={"active_jobs": manager.active_job_ids})
        await manager.shutdown()
        await client.close()
        log.info("shutdown_complete")


app = FastAPI(
    title="Carrier Lookup CRM API",
    description="Batch MC-number lookup using the CarrierCHK carrier endpoint.",
    version="1.2.0",
    lifespan=lifespan,
)

if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(CORS_ORIGINS),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
        max_age=600,
    )

app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)


@app.exception_handler(JobStateError)
async def _job_state_error(request: Request, exc: JobStateError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    # Never leak tracebacks or internal paths to API clients.
    log.exception("unhandled_error", extra={"path": request.url.path})
    return JSONResponse({"detail": "Internal server error."}, status_code=500)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _get_job_or_404(job_id: str) -> dict:
    job = load_job(job_id) if is_valid_job_id(job_id) else None
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _normalize_mc(value: str) -> str:
    mc = str(value or "").strip().upper()
    if mc.startswith("MC"):
        mc = mc[2:].strip()
    if not MC_DIGITS_RE.fullmatch(mc):
        raise HTTPException(status_code=422, detail="MC number must be 1-10 digits.")
    return mc


def _upstream_http_error(exc: CarrierAPIError) -> HTTPException:
    if isinstance(exc, RateLimitError):
        return HTTPException(status_code=429, detail=exc.user_message)
    if exc.kind == "access_restricted":
        return HTTPException(status_code=502, detail=exc.user_message)
    if exc.kind == "invalid_mc":
        return HTTPException(status_code=422, detail=exc.user_message)
    return HTTPException(status_code=502, detail=exc.user_message)


# --------------------------------------------------------------------------- #
# Meta
# --------------------------------------------------------------------------- #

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
        "auth_required": bool(API_TOKEN),
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "timestamp": utc_now(),
        "carrier_client_ready": client.ready,
        "active_jobs": len(manager.active_job_ids),
    }


# --------------------------------------------------------------------------- #
# Lookup
# --------------------------------------------------------------------------- #

@app.post("/api/lookup", dependencies=[Depends(require_api_token)])
async def lookup_one(request: LookupRequest):
    mc = _normalize_mc(request.mc_number)
    try:
        return await client.lookup(mc)
    except CarrierAPIError as exc:
        log.warning("single_lookup_failed", extra={"mc": mc, "kind": exc.kind})
        raise _upstream_http_error(exc) from exc


# --------------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------------- #

@app.post("/api/jobs", response_model=JobAccepted, status_code=202,
          dependencies=[Depends(require_api_token)])
async def create_job(request: BatchRequest):
    total = request.end_mc - request.start_mc + 1
    if total > MAX_JOB_SIZE:
        raise HTTPException(status_code=422, detail=f"Maximum job size is {MAX_JOB_SIZE:,} MC numbers")

    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "start_mc": request.start_mc,
        "end_mc": request.end_mc,
        "total": total,
        "processed": 0,
        "successful": 0,
        "not_found": 0,
        "failed": 0,
        "rate_limited": 0,
        "status": "queued",
        "request_delay_seconds": request.request_delay_seconds,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "resume_count": 0,
    }
    await save_job(job)
    log.info("job_created", extra={"job_id": job_id, "range": f"{request.start_mc}-{request.end_mc}",
                                   "total": total, "delay_s": request.request_delay_seconds})
    manager.start(job)
    return JobAccepted(
        job_id=job_id,
        start_mc=request.start_mc,
        end_mc=request.end_mc,
        total=total,
        status="queued",
    )


@app.get("/api/jobs", dependencies=[Depends(require_api_token)])
async def list_jobs():
    # Counters live in job.json and are maintained incrementally, so this is a
    # cheap directory listing rather than a scan of every record file.
    return {"jobs": load_all_jobs()}


@app.get("/api/stats", dependencies=[Depends(require_api_token)])
async def stats():
    """Aggregate totals derived only from persisted job summaries."""
    jobs = load_all_jobs()
    totals = {
        "jobs": len(jobs),
        "queued": 0,
        "running": 0,
        "paused": 0,
        "completed": 0,
        "failed": 0,
        "cancelled": 0,
        "records_processed": 0,
        "successful": 0,
        "not_found": 0,
        "failed_records": 0,
        "rate_limited": 0,
    }
    for job in jobs:
        status = job.get("status")
        if status in totals:
            totals[status] += 1
        totals["records_processed"] += int(job.get("processed") or 0)
        totals["successful"] += int(job.get("successful") or 0)
        totals["not_found"] += int(job.get("not_found") or 0)
        totals["failed_records"] += int(job.get("failed") or 0)
        totals["rate_limited"] += int(job.get("rate_limited") or 0)
    return totals


@app.get("/api/jobs/{job_id}", dependencies=[Depends(require_api_token)])
async def get_job(job_id: str):
    return _get_job_or_404(job_id)


@app.get("/api/jobs/{job_id}/results", dependencies=[Depends(require_api_token)])
async def get_job_results(
    job_id: str,
    limit: int | None = Query(default=None, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    q: str | None = Query(default=None, max_length=120),
    status: str | None = Query(default=None, max_length=40),
    classification: str | None = Query(default=None, max_length=60),
):
    """Records for one job.

    Without `limit` the full set is returned (original behaviour). The
    dashboard uses `limit`/`offset` with server-side filtering so large jobs
    never need thousands of rows in the browser at once.
    """
    job = _get_job_or_404(job_id)
    records = sort_records(load_results(job_id))

    if q:
        needle = q.strip().lower()
        records = [
            record
            for record in records
            if needle
            in " ".join(
                str(value or "")
                for value in (
                    record.get("mc_number"),
                    record.get("dot_number"),
                    (record.get("company") or {}).get("legal_name"),
                    (record.get("company") or {}).get("dba_name"),
                    (record.get("business_classification") or {}).get("display_label"),
                )
            ).lower()
        ]
    if status and status != "all":
        records = [record for record in records if record.get("lookup_status") == status]
    if classification and classification != "all":
        records = [
            record
            for record in records
            if (record.get("business_classification") or {}).get("display_category") == classification
        ]

    total = len(records)
    if limit is not None:
        records = records[offset : offset + limit]

    return {
        "job_id": job_id,
        "status": job["status"],
        "count": len(records),
        "total": total,
        "offset": offset,
        "limit": limit,
        "results": records,
    }


@app.get("/api/jobs/{job_id}/records/{mc_number}", dependencies=[Depends(require_api_token)])
async def get_job_record(job_id: str, mc_number: str):
    _get_job_or_404(job_id)
    from .job_store import load_record

    record = load_record(job_id, _normalize_mc(mc_number))
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    return record


@app.get("/api/jobs/{job_id}/download", dependencies=[Depends(require_api_token)])
async def download_job_results(job_id: str):
    job = _get_job_or_404(job_id)
    # Read-only: the aggregate snapshot is refreshed at completion/pause, and
    # load_results falls back to the durable per-record files.
    records = sort_records(load_results(job_id))
    if not (job_dir(job_id) / "results.json").exists():
        await save_results(job_id, records)
    path = job_dir(job_id) / "results.json"
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"carrierchk_mc_{job['start_mc']}_{job['end_mc']}.json",
    )


@app.post("/api/jobs/{job_id}/resume", response_model=JobAccepted, status_code=202,
          dependencies=[Depends(require_api_token)])
async def resume_job(job_id: str):
    job = _get_job_or_404(job_id)
    if manager.is_active(job_id):
        raise HTTPException(status_code=409, detail="Job is already running")
    status = job.get("status")
    if status == "completed":
        raise HTTPException(status_code=409, detail="Completed jobs cannot be resumed")
    if status == "running":
        raise HTTPException(status_code=409, detail="Job is already running")
    if status not in RESUMABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"A {status} job cannot be resumed")

    job["status"] = "queued"
    job["resume_count"] = int(job.get("resume_count", 0)) + 1
    job["updated_at"] = utc_now()
    await save_job(job)
    log.info("job_resumed", extra={"job_id": job_id, "resume_count": job["resume_count"]})
    manager.start(job, resumed=True)
    return JobAccepted(
        job_id=job_id,
        start_mc=job["start_mc"],
        end_mc=job["end_mc"],
        total=job["total"],
        status="queued",
    )


@app.post("/api/jobs/{job_id}/cancel", dependencies=[Depends(require_api_token)])
async def cancel_job(job_id: str):
    job = _get_job_or_404(job_id)
    if manager.cancel(job_id):
        log.info("job_cancel_requested", extra={"job_id": job_id})
        return {"job_id": job_id, "status": "cancelling"}
    if job.get("status") in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail=f"Job is already {job.get('status')}")
    job["status"] = "cancelled"
    job["cancelled_at"] = utc_now()
    job["updated_at"] = utc_now()
    await save_job(job)
    log.info("job_cancelled", extra={"job_id": job_id})
    return {"job_id": job_id, "status": "cancelled"}
