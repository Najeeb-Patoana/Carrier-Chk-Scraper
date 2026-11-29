"""Job engine: lifecycle, counters, pause/resume/cancel, crash recovery."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app import job_store
from app.jobs import JobManager
from app.job_store import load_job, load_results, save_job_sync as save_job, utc_now

from helpers import carrier_payload


def make_job(job_id: str, start: int, end: int, *, status: str = "queued") -> dict:
    return {
        "job_id": job_id,
        "start_mc": start,
        "end_mc": end,
        "total": end - start + 1,
        "processed": 0,
        "successful": 0,
        "not_found": 0,
        "failed": 0,
        "rate_limited": 0,
        "status": status,
        "request_delay_seconds": 0,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "resume_count": 0,
    }


JOB_ID = "a" * 32


def routes_for(*mcs: str, not_found: tuple[str, ...] = ()) -> dict:
    routes = {mc: httpx.Response(200, json=carrier_payload(mc)) for mc in mcs}
    for mc in not_found:
        routes[mc] = httpx.Response(404)
    return routes


@pytest.mark.asyncio
async def test_job_processes_range_and_counts(make_client):
    client = make_client(routes_for("100", "101", not_found=("102",)))
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 100, 102))

    manager.start(load_job(JOB_ID))
    await manager.wait_idle()

    job = load_job(JOB_ID)
    assert job["status"] == "completed"
    assert job["processed"] == 3
    assert job["successful"] == 2
    assert job["not_found"] == 1
    assert job["failed"] == 0
    assert job["next_mc"] is None
    assert job["finished_at"]
    assert len(load_results(JOB_ID)) == 3


@pytest.mark.asyncio
async def test_429_pauses_job_and_preserves_completed_records(make_client):
    routes = routes_for("200")
    routes["201"] = httpx.Response(429)
    client = make_client(routes, max_retries=0)
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 200, 203))

    manager.start(load_job(JOB_ID))
    await manager.wait_idle()

    job = load_job(JOB_ID)
    assert job["status"] == "paused"
    assert job["paused_reason"]
    assert job["next_mc"] == 201
    # Completed work survives the pause.
    assert job["successful"] == 1
    records = {r["mc_number"]: r for r in load_results(JOB_ID)}
    assert records["200"]["lookup_status"] == "success"
    assert records["201"]["lookup_status"] == "rate_limited"


@pytest.mark.asyncio
async def test_resume_skips_finished_records_and_completes(make_client):
    fetched: list[str] = []

    def counting(mc: str):
        def handler(request):
            fetched.append(mc)
            return httpx.Response(200, json=carrier_payload(mc))

        return handler

    routes = {"300": counting("300"), "302": counting("302")}
    routes["301"] = httpx.Response(429)
    client = make_client(routes, max_retries=0)
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 300, 302))
    manager.start(load_job(JOB_ID))
    await manager.wait_idle()
    assert load_job(JOB_ID)["status"] == "paused"

    # Upstream recovers.
    client.routes["301"] = httpx.Response(200, json=carrier_payload("301"))
    job = load_job(JOB_ID)
    job["status"] = "queued"
    save_job(job)
    manager.start(load_job(JOB_ID), resumed=True)
    await manager.wait_idle()

    final = load_job(JOB_ID)
    assert final["status"] == "completed"
    assert final["successful"] == 3
    assert final["processed"] == 3
    # MC 300 was not fetched a second time after the pause.
    assert fetched.count("300") == 1
    assert fetched.count("302") == 1


@pytest.mark.asyncio
async def test_error_record_does_not_stop_the_job(make_client):
    routes = routes_for("400", "402")
    routes["401"] = httpx.Response(500)
    client = make_client(routes, max_retries=0)
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 400, 402))
    manager.start(load_job(JOB_ID))
    await manager.wait_idle()

    job = load_job(JOB_ID)
    assert job["status"] == "completed"
    assert job["failed"] == 1
    assert job["successful"] == 2


@pytest.mark.asyncio
async def test_cancel_marks_job_cancelled_and_keeps_records(make_client):
    async def slow(request):
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=carrier_payload(request.url.params["value"]))

    client = make_client({"500": slow, "501": slow, "502": slow})
    manager = JobManager(client)
    job = make_job(JOB_ID, 500, 502)
    job["request_delay_seconds"] = 0.05
    save_job(job)

    manager.start(load_job(JOB_ID))
    await asyncio.sleep(0.08)
    assert manager.cancel(JOB_ID) is True
    await manager.wait_idle()

    final = load_job(JOB_ID)
    assert final["status"] == "cancelled"
    assert final["cancelled_at"]
    # Whatever completed before the cancel is still on disk.
    assert load_results(JOB_ID)


@pytest.mark.asyncio
async def test_cancel_when_idle_returns_false(make_client):
    manager = JobManager(make_client({}))
    assert manager.cancel(JOB_ID) is False


@pytest.mark.asyncio
async def test_only_one_job_runs_at_a_time(make_client):
    """Second job must stay queued while the first holds the worker slot."""
    order: list[str] = []

    async def slow(request):
        mc = request.url.params["value"]
        order.append(f"start-{mc}")
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=carrier_payload(mc))

    client = make_client({"600": slow, "700": slow})
    manager = JobManager(client)
    job_a = make_job("a" * 32, 600, 600)
    job_b = make_job("b" * 32, 700, 700)
    save_job(job_a)
    save_job(job_b)

    manager.start(load_job(job_a["job_id"]))
    await asyncio.sleep(0.01)
    manager.start(load_job(job_b["job_id"]))
    await manager.wait_idle()

    assert load_job(job_a["job_id"])["status"] == "completed"
    assert load_job(job_b["job_id"])["status"] == "completed"
    # Serialized, never interleaved.
    assert order == ["start-600", "start-700"]


@pytest.mark.asyncio
async def test_corrupt_record_file_is_tolerated(make_client):
    client = make_client(routes_for("800"))
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 800, 800))
    records_dir = job_store.job_dir(JOB_ID) / "records"
    records_dir.mkdir(parents=True, exist_ok=True)
    (records_dir / "799.json").write_text("{ this is not json", encoding="utf-8")

    manager.start(load_job(JOB_ID))
    await manager.wait_idle()

    assert load_job(JOB_ID)["status"] == "completed"


@pytest.mark.asyncio
async def test_non_numeric_mc_in_record_does_not_crash_sorting(make_client):
    """The old code did int(r.get("mc_number", 0)) and raised ValueError."""
    client = make_client(routes_for("900"))
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 900, 900))
    records_dir = job_store.job_dir(JOB_ID) / "records"
    records_dir.mkdir(parents=True, exist_ok=True)
    (records_dir / "abc.json").write_text(
        '{"mc_number": "abc", "lookup_status": "success"}', encoding="utf-8"
    )

    manager.start(load_job(JOB_ID))
    await manager.wait_idle()

    assert load_job(JOB_ID)["status"] == "completed"


@pytest.mark.asyncio
async def test_shutdown_cancels_running_jobs(make_client):
    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=carrier_payload(request.url.params["value"]))

    client = make_client({"950": slow, "951": slow})
    manager = JobManager(client)
    save_job(make_job(JOB_ID, 950, 951))
    manager.start(load_job(JOB_ID))
    await asyncio.sleep(0.02)

    await manager.shutdown()
    assert load_job(JOB_ID)["status"] == "cancelled"


@pytest.mark.asyncio
async def test_start_after_shutdown_is_refused(make_client):
    from app.jobs import JobStateError

    manager = JobManager(make_client({}))
    await manager.shutdown()
    save_job(make_job(JOB_ID, 1, 1))
    with pytest.raises(JobStateError):
        manager.start(load_job(JOB_ID))


def test_compute_counts_deduplicates_by_mc():
    records = [
        {"mc_number": "1", "lookup_status": "success"},
        {"mc_number": "1", "lookup_status": "error"},
        {"mc_number": "2", "lookup_status": "not_found"},
        {"mc_number": "3", "lookup_status": "rate_limited"},
    ]
    counts = job_store.compute_counts(records)
    # First record wins for a duplicated MC, and `processed` counts each MC once.
    assert counts == {
        "processed": 3,
        "successful": 1,
        "not_found": 1,
        "failed": 0,
        "rate_limited": 1,
    }


def test_job_dir_rejects_path_traversal():
    for bad in ("../etc", "..", "a/b", "A" * 32, "", "x" * 32, "0" * 31):
        with pytest.raises(ValueError):
            job_store.job_dir(bad)


def test_job_dir_accepts_valid_id():
    path = job_store.job_dir("0123456789abcdef0123456789abcdef")
    assert path.name == "0123456789abcdef0123456789abcdef"
