import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from .config import OUTPUT_DIR

_lock = Lock()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def job_dir(job_id: str) -> Path:
    return OUTPUT_DIR / "jobs" / job_id


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    serialized = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    with _lock:
        temp_path.write_text(serialized, encoding="utf-8")
        temp_path.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_job(job: dict):
    write_json(job_dir(job["job_id"]) / "job.json", job)


def save_record(job_id: str, record: dict):
    mc = str(record.get("mc_number", "unknown"))
    # MC values are numeric in this application; sanitize defensively for filenames.
    safe_mc = "".join(ch for ch in mc if ch.isdigit()) or "unknown"
    write_json(job_dir(job_id) / "records" / f"{safe_mc}.json", record)


def load_record(job_id: str, mc_number: str):
    safe_mc = "".join(ch for ch in str(mc_number) if ch.isdigit()) or "unknown"
    path = job_dir(job_id) / "records" / f"{safe_mc}.json"
    if not path.exists():
        return None
    try:
        return read_json(path)
    except (OSError, ValueError):
        return None


def load_all_records(job_id: str):
    directory = job_dir(job_id) / "records"
    if not directory.exists():
        return []
    records = []
    for path in sorted(directory.glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else -1):
        try:
            record = read_json(path)
            if isinstance(record, dict):
                records.append(record)
        except (OSError, ValueError):
            continue
    return records


def save_results(job_id: str, records: list):
    write_json(job_dir(job_id) / "results.json", records)


def load_job(job_id: str):
    path = job_dir(job_id) / "job.json"
    if not path.exists():
        return None
    try:
        return read_json(path)
    except (OSError, ValueError):
        return None


def load_results(job_id: str):
    # Individual record files are the durable source of truth. This also means
    # the results endpoint remains current between periodic results.json snapshots.
    records = load_all_records(job_id)
    if records:
        return records
    path = job_dir(job_id) / "results.json"
    if not path.exists():
        return []
    try:
        return read_json(path)
    except (OSError, ValueError):
        return []
