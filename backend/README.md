# Carrier Lookup CRM

A small FastAPI service that looks up MC numbers through the observed CarrierCHK endpoint:

`GET https://carrierchk.com/api/carrier?type=mc&value={MC_NUMBER}`

It processes a numeric MC range (maximum 1,000 numbers per batch), normalizes the carrier fields, and stores results as JSON files. It does not use a browser.

## Important

- Confirm that your use of CarrierCHK's endpoint is permitted by its terms and any applicable usage limits.
- The default request delay is 1 second between MC lookups. Keep the rate conservative; increase it only if the service explicitly permits it.
- HTTP 429 responses are retried with backoff. Do not attempt to bypass rate limits, authentication, CAPTCHA, or other access controls.
- The service stores JSON only. Each record is saved separately and the batch is also written to `results.json` as it progresses.
- A batch is limited to 1,000 MC numbers inclusive.
- The in-memory job runner is intended for a single-process local/internal deployment. For production multi-worker deployments, move job execution to a durable queue.

## 1. Install (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 2. Run

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open:

- API documentation: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

## 3. Test one MC

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/lookup `
  -ContentType "application/json" `
  -Body '{"mc_number":"658934"}'
```

## 4. Start a batch

Example: MC 658900 through 658999 (100 lookups).

```powershell
$job = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/jobs `
  -ContentType "application/json" `
  -Body '{"start_mc":658900,"end_mc":658999,"request_delay_seconds":1.0}'

$job
```

The API returns a `job_id`. Poll progress:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs/$($job.job_id)"
```

Get results:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs/$($job.job_id)/results"
```

Download the JSON file:

```powershell
Invoke-WebRequest `
  -Uri "http://127.0.0.1:8000/api/jobs/$($job.job_id)/download" `
  -OutFile ".\carrier-results.json"
```

## 5. Batch range rules

- `start_mc` and `end_mc` are inclusive.
- `end_mc` must be greater than or equal to `start_mc`.
- A request cannot exceed 1,000 MC numbers.
- A lookup that returns no carrier is recorded with `lookup_status: "not_found"`.
- A request that fails after retries is recorded with `lookup_status: "error"` and an error message.
- Missing fields remain `null`; they are not fabricated.

## 6. JSON output layout

```text
output/
└── jobs/
    └── <job_id>/
        ├── job.json
        ├── results.json
        └── records/
            ├── 658900.json
            ├── 658901.json
            └── ...
```

## 7. API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/lookup` | Look up one MC |
| POST | `/api/jobs` | Start an MC range job |
| GET | `/api/jobs` | List jobs |
| GET | `/api/jobs/{job_id}` | Read job progress |
| GET | `/api/jobs/{job_id}/results` | Read current results |
| GET | `/api/jobs/{job_id}/download` | Download aggregate JSON |

## Notes on source fields

The normalizer maps CarrierCHK's observed `carrier` and `extra` response objects. Authority status codes are mapped as `A = Active`, `I = Inactive`, and `N = No Authority`. The original authority records and insurance policy objects are retained in the output for traceability.

The API response's `power_units` and `total_power_units` may differ in some records. The output uses the first available field in this order: `power_units`, `total_power_units`, `nbr_power_unit`. Fleet equipment counts are taken from the corresponding owned/leased source fields.

Insurance is labeled `Not on File` when no policy records or pending filings are returned and the carrier status is present. Validate this interpretation against CarrierCHK's displayed wording before using it for operational decisions.

## Business-role classification and insurance interpretation

Each normalized result includes `business_classification` with separate current, historical, and pending roles:

- `current_roles`: only roles whose authority status is `A` (active).
- `historical_roles`: roles supported by explicit granted-authority history or revocation records.
- `pending_roles`: roles with a pending application flag. Pending is not active authority.
- `display_label` / `display_category`: frontend-friendly classification. Use these for the visible role badge.
- `is_carrier` / `is_broker`: role evidence exists now or historically. These are **not** current-authority checks.
- `is_current_carrier` / `is_current_broker`: safe booleans for current active-authority checks.

`status_code` is kept as `company.registration_status`; it does not determine broker/carrier role. `carrier_operation` and `classdef` are operational classifications, not role classifiers. Unknown `carship` values are preserved under `source_metadata` and are not used to guess a role.

Insurance arrays are preserved as `insurance.filings` and `insurance.pending_filings`. The normalizer deliberately does not call every returned filing an active policy: a filing's effective status must be evaluated from its actual coverage dates, cancellation/revocation information, insurer, and required coverage limits. Empty arrays produce `no_filing_records_returned`, not a definitive statement that the company has no insurance anywhere.

Run the normalization tests from the project root:

```powershell
python -m unittest discover -s tests -v
```

The classification is an evidence-based interpretation of the CarrierCHK response fields. Verify critical operating-authority and insurance decisions against the authoritative FMCSA records before dispatch or onboarding.
