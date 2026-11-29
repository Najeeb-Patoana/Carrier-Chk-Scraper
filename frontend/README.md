# Carrier Lookup Dashboard (separate frontend)

A standalone React + Vite dashboard for the existing Carrier Lookup FastAPI backend. The frontend and backend remain separate projects and communicate only through the backend's existing HTTP API.

## Features

- Overview dashboard with job totals, active jobs, completed jobs, and processed MC count.
- Batch job creation with inclusive MC range validation (maximum 5,000) and request delay.
- Jobs list with status, progress, counts, selected-job details, and auto-refresh.
- Results table with search and lookup-status filters.
- Carrier detail drawer with company, authority, fleet, insurance, and cargo information.
- JSON export using the backend download endpoint.
- Single-MC quick lookup.
- API health indicator.

## Requirements

- Node.js 20 or newer
- Existing FastAPI backend running on `http://127.0.0.1:8000`

## Run on Windows PowerShell

Open a new PowerShell terminal in this frontend folder:

```powershell
Copy-Item .env.example .env
npm install
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://127.0.0.1:5173`).

Keep the backend in its own terminal and its own project folder:

```powershell
# Run this from the backend project folder
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The Vite development server proxies `/api` and `/health` to FastAPI. This avoids adding CORS middleware or mixing frontend code into the backend.

## Configure a different backend address

Edit `.env`:

```env
VITE_API_PROXY_TARGET=http://127.0.0.1:8000
```

Restart `npm run dev` after changing the environment file.

## Production build

```powershell
npm run build
```

The static site is generated in `dist/`. Serve `dist/` from any static web server. To call the API from a deployed frontend, configure a same-origin reverse proxy for `/api` and `/health` to the FastAPI service (recommended). If using a different API origin directly, set `VITE_API_BASE_URL` at build time and configure the backend's CORS allowlist for that exact frontend origin.

## Backend compatibility

Uses only existing endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | API connection status |
| POST | `/api/lookup` | Single MC lookup |
| GET | `/api/jobs` | List jobs |
| POST | `/api/jobs` | Create batch job |
| GET | `/api/jobs/{job_id}` | Job progress |
| GET | `/api/jobs/{job_id}/results` | Available normalized records |
| GET | `/api/jobs/{job_id}/download` | Download JSON |

No FastAPI files, schemas, routes, or backend dependencies are changed.

## Notes

- Job and result views refresh every 5 seconds while the dashboard is open.
- The backend rewrites aggregate `results.json` every 25 processed records. During an active job, the progress counter may therefore be ahead of the currently available results count. Individual records are still saved by the backend.
- The backend currently runs jobs in memory. Keep the FastAPI process running until long jobs finish; restarting it interrupts active work.
- Authority and insurance details are presented as returned/normalized data, not as a guarantee of dispatch eligibility. Verify critical operating authority and insurance with FMCSA.
