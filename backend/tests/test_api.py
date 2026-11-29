"""HTTP API contract: validation, security, job routes, recovery."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app import job_store, main
from app.client import CarrierClient
from app.job_store import save_job_sync, utc_now

from helpers import carrier_payload

JOB_ID = "c" * 32


def make_job(job_id: str = JOB_ID, start: int = 1000, end: int = 1002, status: str = "completed") -> dict:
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


@pytest.fixture()
def api(output_dir, monkeypatch):
    """A TestClient with the upstream client replaced by a mock transport."""
    routes = {str(mc): httpx.Response(200, json=carrier_payload(str(mc)))
              for mc in range(1000, 1010)}
    routes["9999"] = httpx.Response(404)

    stub = CarrierClient(
        transport=httpx.MockTransport(lambda request: routes.get(
            request.url.params.get("value"), httpx.Response(404))),
        base_url="https://carrierchk.test/api/carrier",
        max_retries=0,
        sleep=_no_sleep,
    )
    monkeypatch.setattr(main, "client", stub)
    monkeypatch.setattr(main, "manager", main.JobManager(stub))
    with TestClient(main.app) as client:
        yield client


async def _no_sleep(_seconds):
    return None


# -- meta ------------------------------------------------------------------- #

def test_root_and_health(api):
    assert api.get("/").json()["max_job_size"] == 5000
    health = api.get("/health").json()
    assert health["status"] == "healthy"
    assert health["carrier_client_ready"] is True


def test_security_headers_present(api):
    response = api.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


# -- validation ------------------------------------------------------------- #

def test_create_job_rejects_reversed_range(api):
    response = api.post("/api/jobs", json={"start_mc": 2000, "end_mc": 1000,
                                           "request_delay_seconds": 1})
    assert response.status_code == 422
    assert "greater than or equal" in response.text


def test_create_job_rejects_oversized_batch(api):
    response = api.post("/api/jobs", json={"start_mc": 1, "end_mc": 5001,
                                           "request_delay_seconds": 1})
    assert response.status_code == 422
    assert "5,000" in response.text


def test_create_job_accepts_exactly_max_size(api):
    response = api.post("/api/jobs", json={"start_mc": 1, "end_mc": 5000,
                                           "request_delay_seconds": 3600})
    assert response.status_code == 202
    assert response.json()["total"] == 5000


def test_create_job_rejects_negative_start(api):
    assert api.post("/api/jobs", json={"start_mc": -5, "end_mc": 10}).status_code == 422


def test_create_job_rejects_too_short_delay(api):
    assert api.post("/api/jobs", json={"start_mc": 1, "end_mc": 2,
                                       "request_delay_seconds": 0.01}).status_code == 422


def test_create_job_rejects_missing_fields(api):
    assert api.post("/api/jobs", json={}).status_code == 422


def test_oversized_body_rejected(api):
    big = "x" * (main.MAX_REQUEST_BODY_BYTES + 10)
    response = api.post("/api/jobs", content=big.encode(),
                        headers={"content-type": "application/json"})
    assert response.status_code == 413


# -- single lookup ---------------------------------------------------------- #

def test_lookup_success(api):
    body = api.post("/api/lookup", json={"mc_number": "MC1000"}).json()
    assert body["lookup_status"] == "success"


def test_lookup_not_found(api):
    assert api.post("/api/lookup", json={"mc_number": "9999"}).json()["lookup_status"] == "not_found"


def test_lookup_rejects_non_numeric_mc(api):
    assert api.post("/api/lookup", json={"mc_number": "abc"}).status_code == 422


def test_lookup_rejects_empty_mc(api):
    assert api.post("/api/lookup", json={"mc_number": ""}).status_code == 422


def test_lookup_does_not_leak_traceback(api):
    response = api.post("/api/lookup", json={"mc_number": "9999"})
    assert "Traceback" not in response.text


# -- job routes ------------------------------------------------------------- #

def test_invalid_job_id_returns_404(api):
    for bad in ("../etc/passwd", "not-a-job", "A" * 32):
        assert api.get(f"/api/jobs/{bad}").status_code == 404


def test_unknown_job_returns_404(api):
    assert api.get(f"/api/jobs/{'0' * 32}").status_code == 404


def test_list_jobs_returns_created_job(api):
    created = api.post("/api/jobs", json={"start_mc": 1000, "end_mc": 1002,
                                          "request_delay_seconds": 3600}).json()
    jobs = api.get("/api/jobs").json()["jobs"]
    assert any(job["job_id"] == created["job_id"] for job in jobs)


def test_results_pagination_and_filters(api):
    save_job_sync(make_job())
    records_dir = job_store.job_dir(JOB_ID) / "records"
    records_dir.mkdir(parents=True, exist_ok=True)
    for mc in ("1000", "1001", "1002"):
        job_store.write_json_sync(
            records_dir / f"{mc}.json",
            {"mc_number": mc, "lookup_status": "success",
             "company": {"legal_name": f"CARRIER {mc}"},
             "business_classification": {"display_category": "carrier",
                                         "display_label": "Carrier"}},
        )
    job_store.write_json_sync(
        records_dir / "1003.json",
        {"mc_number": "1003", "lookup_status": "not_found"},
    )

    page = api.get(f"/api/jobs/{JOB_ID}/results", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 4
    assert page["count"] == 2
    assert [r["mc_number"] for r in page["results"]] == ["1000", "1001"]

    second = api.get(f"/api/jobs/{JOB_ID}/results", params={"limit": 2, "offset": 2}).json()
    assert [r["mc_number"] for r in second["results"]] == ["1002", "1003"]

    filtered = api.get(f"/api/jobs/{JOB_ID}/results", params={"status": "not_found"}).json()
    assert filtered["total"] == 1

    searched = api.get(f"/api/jobs/{JOB_ID}/results", params={"q": "carrier 1002"}).json()
    assert searched["total"] == 1

    by_class = api.get(f"/api/jobs/{JOB_ID}/results",
                       params={"classification": "carrier"}).json()
    assert by_class["total"] == 3


def test_results_limit_is_bounded(api):
    save_job_sync(make_job())
    assert api.get(f"/api/jobs/{JOB_ID}/results", params={"limit": 5000}).status_code == 422


def test_record_endpoint(api):
    save_job_sync(make_job())
    records_dir = job_store.job_dir(JOB_ID) / "records"
    records_dir.mkdir(parents=True, exist_ok=True)
    job_store.write_json_sync(records_dir / "1000.json",
                              {"mc_number": "1000", "lookup_status": "success"})
    assert api.get(f"/api/jobs/{JOB_ID}/records/1000").json()["mc_number"] == "1000"
    assert api.get(f"/api/jobs/{JOB_ID}/records/4242").status_code == 404


def test_download_returns_json_file(api):
    save_job_sync(make_job())
    records_dir = job_store.job_dir(JOB_ID) / "records"
    records_dir.mkdir(parents=True, exist_ok=True)
    job_store.write_json_sync(records_dir / "1000.json",
                              {"mc_number": "1000", "lookup_status": "success"})
    response = api.get(f"/api/jobs/{JOB_ID}/download")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()[0]["mc_number"] == "1000"


def test_resume_completed_job_is_refused(api):
    save_job_sync(make_job(status="completed"))
    response = api.post(f"/api/jobs/{JOB_ID}/resume")
    assert response.status_code == 409
    assert "cannot be resumed" in response.text.lower()


def test_cancel_finished_job_is_refused(api):
    save_job_sync(make_job(status="completed"))
    assert api.post(f"/api/jobs/{JOB_ID}/cancel").status_code == 409


def test_resume_paused_job_is_accepted(api):
    save_job_sync(make_job(start=1000, end=1001, status="paused"))
    response = api.post(f"/api/jobs/{JOB_ID}/resume")
    assert response.status_code == 202
    assert response.json()["status"] == "queued"


def test_stats_endpoint_uses_persisted_counters(api):
    job = make_job()
    job.update({"processed": 3, "successful": 2, "not_found": 1})
    save_job_sync(job)
    stats = api.get("/api/stats").json()
    assert stats["jobs"] == 1
    assert stats["completed"] == 1
    assert stats["records_processed"] == 3
    assert stats["successful"] == 2


# -- auth ------------------------------------------------------------------- #

def test_token_protects_api_when_configured(api, monkeypatch):
    monkeypatch.setattr(main, "API_TOKEN", "s3cret")
    assert api.get("/api/jobs").status_code == 401
    assert api.get("/health").status_code == 200
    assert api.get("/api/jobs", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert api.get("/api/jobs", headers={"Authorization": "Bearer wrong"}).status_code == 401


# -- recovery --------------------------------------------------------------- #

def test_interrupted_jobs_are_paused_on_startup(output_dir):
    job = make_job(status="running")
    save_job_sync(job)
    assert main._mark_interrupted_jobs() == 1
    recovered = job_store.load_job(JOB_ID)
    assert recovered["status"] == "paused"
    assert "restarted" in recovered["paused_reason"]
