import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from .client import CarrierClient, CarrierAPIError
from .config import OUTPUT_DIR, MAX_BATCH_SIZE, DEFAULT_REQUEST_DELAY
from .job_store import (
    job_dir, save_job, save_record, save_results, load_job, load_results, write_json
)
from .schemas import LookupRequest, BatchRequest, JobAccepted

app = FastAPI(
    title="Carrier Lookup CRM API",
    description="Batch MC-number lookup using the CarrierCHK carrier endpoint.",
    version="1.0.0",
)

client = CarrierClient()
active_tasks: dict[str, asyncio.Task] = {}


def now():
    return datetime.now(timezone.utc).isoformat()


@app.on_event("startup")
async def startup():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/")
async def root():
    return {
        "name": "Carrier Lookup CRM API",
        "status": "online",
        "docs": "/docs",
        "max_batch_size": MAX_BATCH_SIZE,
        "storage": "JSON files",
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": now()}


@app.post("/api/lookup")
async def lookup_one(request: LookupRequest):
    mc = request.mc_number.strip().upper().removeprefix("MC")
    if not mc.isdigit():
        raise HTTPException(status_code=422, detail="MC number must contain digits only")
    try:
        return await client.lookup(mc)
    except CarrierAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


async def process_job(job_id: str, start_mc: int, end_mc: int, delay: float):
    job = load_job(job_id)
    records = []
    job["status"] = "running"
    job["started_at"] = now()
    save_job(job)

    try:
        for mc in range(start_mc, end_mc + 1):
            try:
                record = await client.lookup(str(mc))
            except Exception as exc:
                record = {
                    "mc_number": str(mc),
                    "lookup_status": "error",
                    "error": str(exc),
                    "source": "carrierchk.com",
                }

            records.append(record)
            save_record(job_id, record)
            job["processed"] = len(records)
            job["successful"] = sum(r.get("lookup_status") == "success" for r in records)
            job["not_found"] = sum(r.get("lookup_status") == "not_found" for r in records)
            job["failed"] = sum(r.get("lookup_status") == "error" for r in records)
            job["updated_at"] = now()
            save_job(job)
            save_results(job_id, records)

            if mc < end_mc:
                await asyncio.sleep(delay)

        job["status"] = "completed"
    except asyncio.CancelledError:
        job["status"] = "cancelled"
        raise
    except Exception as exc:
        job["status"] = "failed"
        job["error"] = str(exc)
    finally:
        job["finished_at"] = now()
        save_job(job)
        save_results(job_id, records)
        active_tasks.pop(job_id, None)


@app.post("/api/jobs", response_model=JobAccepted, status_code=202)
async def create_job(request: BatchRequest):
    total = request.end_mc - request.start_mc + 1
    if total > MAX_BATCH_SIZE:
        raise HTTPException(status_code=422, detail="Maximum batch size is 1,000 MC numbers")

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
        "status": "queued",
        "request_delay_seconds": request.request_delay_seconds,
        "created_at": now(),
    }
    save_job(job)
    task = asyncio.create_task(
        process_job(job_id, request.start_mc, request.end_mc, request.request_delay_seconds)
    )
    active_tasks[job_id] = task
    return JobAccepted(
        job_id=job_id,
        start_mc=request.start_mc,
        end_mc=request.end_mc,
        total=total,
        status="queued",
    )


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/jobs/{job_id}/results")
async def get_job_results(job_id: str):
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job_id,
        "status": job["status"],
        "count": len(load_results(job_id)),
        "results": load_results(job_id),
    }


@app.get("/api/jobs/{job_id}/download")
async def download_job_results(job_id: str):
    job = load_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    path = job_dir(job_id) / "results.json"
    if not path.exists():
        save_results(job_id, [])
    return FileResponse(
        path,
        media_type="application/json",
        filename=f"carrierchk_mc_{job['start_mc']}_{job['end_mc']}.json",
    )


@app.get("/api/jobs")
async def list_jobs():
    root = OUTPUT_DIR / "jobs"
    if not root.exists():
        return {"jobs": []}
    jobs = []
    for path in sorted(root.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            import json
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return {"jobs": jobs}
