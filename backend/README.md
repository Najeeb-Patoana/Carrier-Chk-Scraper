# Carrier Lookup CRM — backend

FastAPI service that looks up US trucking companies by MC number through the
CarrierCHK carrier endpoint, persists normalized records as JSON, and exposes a
small HTTP API for the separate React frontend.

## Setup (Windows, PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then edit .env
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Bash equivalent:

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The app reads configuration from the **process environment**; it does not parse
`.env` itself. Export the variables or let your process manager inject them.

## Tests

```bash
pip install pytest pytest-asyncio
python -m pytest -q
```

Every test uses an `httpx.MockTransport` — no test contacts the live
CarrierCHK API — and a temporary output directory, so the suite never touches
your real job data.

## Layout

| File | Responsibility |
|---|---|
| `app/config.py` | Environment configuration with safe fallbacks |
| `app/logging_config.py` | Text or JSON structured logging |
| `app/schemas.py` | Request validation (MC format, range, delay) |
| `app/client.py` | Upstream HTTP client: retries, `Retry-After`, error classification |
| `app/normalizer.py` | Raw payload → normalized carrier record |
| `app/job_store.py` | Atomic JSON persistence, counters, path validation |
| `app/jobs.py` | Job lifecycle: run, pause, resume, cancel, shutdown |
| `app/main.py` | HTTP routes, middleware, auth, startup recovery |

## Storage

```
output/jobs/<job_id>/job.json            job summary + counters
output/jobs/<job_id>/records/<mc>.json   one file per MC (durable source of truth)
output/jobs/<job_id>/results.json        aggregate snapshot (written at pause/completion)
```

* Writes are temp-file + `os.replace`, so a crash cannot leave half-written JSON.
* `job.json` carries the counters, so listing jobs does not scan record files.
* A corrupt record file is skipped with a warning; it never breaks a job.
* Job ids are validated against `^[0-9a-f]{32}$` before ever becoming a path, so
  path traversal is not reachable from the API.

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/` | Service metadata |
| GET | `/health` | Liveness + client readiness |
| GET | `/api/stats` | Aggregates across all jobs |
| POST | `/api/lookup` | Single MC lookup (not persisted) |
| POST | `/api/jobs` | Create a batch job |
| GET | `/api/jobs` | All jobs, newest first |
| GET | `/api/jobs/{id}` | One job with live counters |
| GET | `/api/jobs/{id}/results` | Records; supports `limit`, `offset`, `q`, `status`, `classification` |
| GET | `/api/jobs/{id}/records/{mc}` | One record |
| GET | `/api/jobs/{id}/download` | JSON export (read-only) |
| POST | `/api/jobs/{id}/resume` | Resume a paused/failed/cancelled job |
| POST | `/api/jobs/{id}/cancel` | Cancel a queued/running/paused job |

`GET /api/jobs/{id}/results` without `limit` returns every record (original
behaviour). With `limit` it returns one page plus `total`, which is what the
dashboard uses so a 5,000-record job never has to be held in the browser.

### Job states

```
queued ──► running ──► completed
             │  │
             │  └──► paused ──► (resume) ──► running
             └──────► failed ──► (resume) ──► running
queued/running/paused ──► cancelled
```

A job is `paused` when the provider keeps returning HTTP 429 after the
configured retries. Completed records are kept; resume retries from the first
unfinished MC. `failed` means the job stopped on an internal error; it is also
resumable.

## Rate limiting

The provider is rate limited and the client is deliberately conservative:

* One lookup at a time, `REQUEST_DELAY_SECONDS` apart (default 3 s).
* `Retry-After` is honoured. If it asks for longer than `RETRY_MAX_SECONDS`, the
  client **stops and pauses the job** rather than retrying early.
* Otherwise bounded exponential backoff with positive jitter.
* After `MAX_RETRIES` the job pauses. The app never tries to work around
  upstream access controls.

Only one job runs at a time, on purpose: two concurrent batches would double the
request rate and trigger 429 for both.

## Deployment limitations (read before exposing this)

* **In-process job manager.** There is no queue broker. Jobs live in the memory
  of one uvicorn process and survive restarts only as `paused`, resumable state.
* **Run exactly one worker.** `uvicorn --workers N` would give each process its
  own task table and allow two processes to claim the same job. Use one worker,
  or move to a real queue before scaling out.
* **One output directory per process.** Two backends pointed at the same
  `output/` directory will fight over `job.json`. The second process to start
  marks the other's in-flight jobs `paused`.
* **No authentication by default.** Set `CARRIER_API_TOKEN` before exposing the
  service beyond localhost. Without it, anyone who can reach the port can create
  jobs and consume your provider quota.
* JSON storage is fine at the scale this tool operates (thousands of records per
  job). It is not a database: there is no cross-process locking and no query
  engine. A move to SQLite/Postgres is only warranted if you need multi-worker
  execution or concurrent operators.
