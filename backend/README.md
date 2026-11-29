# Carrier Lookup CRM — backend update

This package contains a compatible update for the backend `app/` package. It keeps the existing core routes and adds job resume/cancel endpoints.

## Included

- `app/config.py` — centralized 5,000-record limit and conservative rate-limit settings.
- `app/client.py` — one shared `httpx.AsyncClient`, connection reuse, `Retry-After` support (seconds or HTTP date), bounded exponential backoff with positive jitter, and explicit error classification.
- `app/main.py` — sequential job processing, pauses a batch after persistent HTTP 429, periodic progress/results snapshots, restart recovery, resume and cancel routes.
- `app/job_store.py` — atomic JSON writes and per-MC record files as durable source of truth.
- `app/schemas.py` — validates inclusive ranges up to `MAX_JOB_SIZE`.
- `app/normalizer.py` — defensive record-array handling and the authority/insurance classification model supplied in the conversation.

## Install safely (WSL)

Run from your existing backend directory, not from the extracted ZIP directory:

```bash
# 1. Make a timestamped backup of the current app package
cp -a app "app.backup.$(date +%Y%m%d-%H%M%S)"

# 2. Extract this ZIP somewhere temporary, then copy its app directory
# Example if the ZIP is in ~/Downloads:
mkdir -p /tmp/carrier-backend-update
unzip ~/Downloads/carrier-lookup-backend-update.zip -d /tmp/carrier-backend-update
cp -a /tmp/carrier-backend-update/app/. ./app/

# 3. Install/update dependencies in your active environment
pip install -r /tmp/carrier-backend-update/requirements.txt

# 4. Check syntax and imports
python -m compileall -q app
python -c "from app.config import MAX_JOB_SIZE; from app.main import app; print('Max job size:', MAX_JOB_SIZE); print('Routes:', len(app.routes))"

# 5. Start the API
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

If your ZIP was extracted to a different path, adjust the `/tmp/carrier-backend-update` path accordingly. Keep your existing `output/` directory; do not delete it. Existing per-MC records and jobs remain readable.

## Configuration

Defaults are deliberately conservative because CarrierCHK's actual request quota is unknown:

- One request at a time.
- 3 seconds between successful/ordinary completed lookups.
- Up to 5 retries for HTTP 429 and transient network/server errors.
- For HTTP 429, honors `Retry-After` when provided. If absent, waits approximately 30, 60, 120, 240, then 300 seconds (plus positive jitter), before pausing the job.
- The 5,000 MC limit is inclusive: `end_mc - start_mc + 1`.

Override settings with environment variables or a `.env` loader of your own. This app does not automatically load `.env`; export variables in the shell or configure your process manager.

Example:

```bash
export REQUEST_DELAY_SECONDS=3
export MAX_RETRIES=5
export RETRY_BASE_SECONDS=30
export RETRY_MAX_SECONDS=300
```

## API compatibility and added routes

Existing routes are retained:

- `GET /`
- `GET /health`
- `POST /api/lookup`
- `POST /api/jobs`
- `GET /api/jobs`
- `GET /api/jobs/{job_id}`
- `GET /api/jobs/{job_id}/results`
- `GET /api/jobs/{job_id}/download`

New routes:

- `POST /api/jobs/{job_id}/resume` — resumes a paused/interrupted job. Previously successful and not-found MC records are skipped; errors and rate-limited records are retried.
- `POST /api/jobs/{job_id}/cancel` — cancels a running job.

The batch response still includes `job_id`, `start_mc`, `end_mc`, `total`, and `status`. Existing result fields are retained; error records now additionally expose `error_type`, `http_status`, and `retryable` where applicable. A 429 pause is represented as job status `paused` and record status `rate_limited`.

## Important operational notes

1. Do not launch multiple Uvicorn worker processes for this JSON-file/in-memory-task implementation. Use one worker (`--workers 1`, the default) so jobs and the shared client are managed by one process.
2. A backend restart pauses active jobs. Resume them through the new resume endpoint or Swagger UI. Completed/not-found records are not repeated.
3. Each lookup is written to `output/jobs/<job_id>/records/<mc>.json`; the aggregate `results.json` is periodically refreshed and rebuilt at job completion/pause. This limits large repeated JSON writes while retaining per-record durability.
4. Persistent HTTP 429 responses pause a job after retries. Do not lower delays or increase concurrency to bypass provider restrictions. Contact CarrierCHK for its documented rate limits if 429s continue.
5. This update does not include the separate React frontend. The existing frontend can continue using the existing routes; to expose Resume/Cancel buttons, wire them to the two added endpoints.
6. JSON-file storage is suitable for a single-process local tool. For multi-user or multi-worker production use, migrate job state and records to a transactional database/queue.

## Quick verification

After starting the server:

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/
```

Create a small test job in Swagger at `/docs` before attempting a large range. The provider's actual rate limit is not known, so no fixed request frequency can be guaranteed.
