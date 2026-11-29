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
    with _lock:
        temp_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        temp_path.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_job(job: dict):
    write_json(job_dir(job["job_id"]) / "job.json", job)


def save_record(job_id: str, record: dict):
    mc = str(record.get("mc_number", "unknown"))
    write_json(job_dir(job_id) / "records" / f"{mc}.json", record)


def save_results(job_id: str, records: list):
    write_json(job_dir(job_id) / "results.json", records)


def load_job(job_id: str):
    path = job_dir(job_id) / "job.json"
    if not path.exists():
        return None
    return read_json(path)


def load_results(job_id: str):
    path = job_dir(job_id) / "results.json"
    if not path.exists():
        return []
    return read_json(path)
