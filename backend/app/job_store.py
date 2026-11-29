"""JSON-file persistence for jobs and per-MC records.

Design notes
------------
* Each record lives in its own file (`records/<mc>.json`). That file is the
  durable source of truth: a crash can lose at most the in-flight record.
* `job.json` carries the counters so listing jobs never has to scan records.
  Counters are reconciled from records at well-defined points (job start,
  restart recovery, completion) and maintained incrementally while running.
* All writes go through a temp file + `os.replace`, which is atomic on POSIX
  and on Windows for files in the same directory.
* Writes are executed in a worker thread so they never block the event loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from .config import OUTPUT_DIR

log = logging.getLogger("carrier.store")

_JOB_ID_RE = re.compile(r"[0-9a-f]{32}")
_DIGITS_RE = re.compile(r"\d+")

_write_lock = Lock()
_summary_cache: dict[str, tuple[float, dict]] = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_valid_job_id(job_id: object) -> bool:
    return isinstance(job_id, str) and bool(_JOB_ID_RE.fullmatch(job_id))


def job_dir(job_id: str) -> Path:
    """Resolve a job directory, refusing anything that is not a safe hex id.

    This is the only place job ids become filesystem paths, so validating here
    makes path traversal structurally impossible for every caller.
    """
    if not is_valid_job_id(job_id):
        raise ValueError("invalid job id")
    return OUTPUT_DIR / "jobs" / job_id


def _safe_mc(mc_number: object) -> str:
    digits = "".join(_DIGITS_RE.findall(str(mc_number if mc_number is not None else "")))
    return digits or "unknown"


def mc_sort_key(record: dict) -> int:
    """Numeric sort key that never raises, even on corrupt records."""
    try:
        return int(str(record.get("mc_number", "")).strip())
    except (TypeError, ValueError):
        return 1 << 62


# --------------------------------------------------------------------------- #
# Low-level read/write
# --------------------------------------------------------------------------- #

def _write_json_sync(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    serialized = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    with _write_lock:
        temp_path.write_text(serialized, encoding="utf-8")
        os.replace(temp_path, path)


async def write_json(path: Path, data) -> None:
    """Atomic write that does not block the event loop."""
    await asyncio.to_thread(_write_json_sync, path, data)


def write_json_sync(path: Path, data) -> None:
    _write_json_sync(path, data)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _read_json_safe(path: Path):
    """Return the parsed JSON, or None when the file is missing/corrupt."""
    try:
        return read_json(path)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("corrupt_json", extra={"path": str(path), "error": type(exc).__name__})
        return None


# --------------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------------- #

def _job_path(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


async def save_job(job: dict) -> None:
    await write_json(_job_path(job["job_id"]), job)


def save_job_sync(job: dict) -> None:
    write_json_sync(_job_path(job["job_id"]), job)


def load_job(job_id: str):
    if not is_valid_job_id(job_id):
        return None
    job = _read_json_safe(_job_path(job_id))
    return job if isinstance(job, dict) else None


def load_all_jobs() -> list[dict]:
    """Every readable job.json, newest first.

    Cached by file mtime so repeated dashboard polls do not re-read the disk.
    Corrupt job files are skipped with a warning instead of failing the list.
    """
    root = OUTPUT_DIR / "jobs"
    if not root.exists():
        return []

    jobs: list[dict] = []
    seen_paths: set[str] = set()
    for path in root.glob("*/job.json"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        key = str(path)
        seen_paths.add(key)
        cached = _summary_cache.get(key)
        if cached and cached[0] == mtime:
            job = cached[1]
        else:
            loaded = _read_json_safe(path)
            if not isinstance(loaded, dict):
                continue
            job = loaded
            if len(_summary_cache) > 4096:
                _summary_cache.clear()
            _summary_cache[key] = (mtime, job)
        if not is_valid_job_id(job.get("job_id")):
            continue
        jobs.append(job)

    for stale in set(_summary_cache) - seen_paths:
        _summary_cache.pop(stale, None)

    jobs.sort(key=lambda job: str(job.get("created_at") or ""), reverse=True)
    return jobs


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #

def _records_dir(job_id: str) -> Path:
    return job_dir(job_id) / "records"


async def save_record(job_id: str, record: dict) -> None:
    path = _records_dir(job_id) / f"{_safe_mc(record.get('mc_number'))}.json"
    await write_json(path, record)


def load_record(job_id: str, mc_number: str):
    if not is_valid_job_id(job_id):
        return None
    record = _read_json_safe(_records_dir(job_id) / f"{_safe_mc(mc_number)}.json")
    return record if isinstance(record, dict) else None


def load_all_records(job_id: str) -> list[dict]:
    if not is_valid_job_id(job_id):
        return []
    directory = _records_dir(job_id)
    if not directory.exists():
        return []
    records: list[dict] = []
    for path in directory.glob("*.json"):
        record = _read_json_safe(path)
        if isinstance(record, dict):
            records.append(record)
    records.sort(key=mc_sort_key)
    return records


async def save_results(job_id: str, records: list) -> None:
    await write_json(job_dir(job_id) / "results.json", records)


def load_results(job_id: str) -> list[dict]:
    """Aggregate snapshot, falling back to the durable per-record files."""
    if not is_valid_job_id(job_id):
        return []
    snapshot = _read_json_safe(job_dir(job_id) / "results.json")
    if isinstance(snapshot, list) and snapshot:
        return snapshot
    return load_all_records(job_id)


# --------------------------------------------------------------------------- #
# Counters
# --------------------------------------------------------------------------- #

STATUS_BUCKETS = {
    "success": "successful",
    "not_found": "not_found",
    "rate_limited": "rate_limited",
    "error": "failed",
}


def compute_counts(records) -> dict:
    counts = {
        "processed": 0,
        "successful": 0,
        "not_found": 0,
        "failed": 0,
        "rate_limited": 0,
    }
    seen: set[str] = set()
    for record in records:
        mc = str(record.get("mc_number"))
        if mc in seen:
            continue
        seen.add(mc)
        counts["processed"] += 1
        bucket = STATUS_BUCKETS.get(record.get("lookup_status"))
        if bucket:
            counts[bucket] += 1
    return counts


def apply_counts(job: dict, counts: dict) -> dict:
    for key, value in counts.items():
        job[key] = value
    return job


def reconcile_job(job: dict) -> dict:
    """Recompute counters from durable record files and persist the result."""
    counts = compute_counts(load_all_records(job["job_id"]))
    apply_counts(job, counts)
    save_job_sync(job)
    return job
