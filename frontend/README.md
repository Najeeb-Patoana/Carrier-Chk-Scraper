# Carrier Lookup CRM — frontend

React + Vite operations console for the Carrier Lookup FastAPI backend. The
frontend and backend stay separate projects and talk only over HTTP.

## Setup

```bash
cd frontend
npm install
cp .env.example .env    # optional; only needed for a non-default backend
npm run dev
```

Open http://127.0.0.1:5173. The dev server proxies `/api` and `/health` to
`http://127.0.0.1:8000`, so no CORS configuration is required in development.

Start the backend in its own terminal:

```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Scripts

| Command | Purpose |
|---|---|
| `npm run dev` | Dev server with API proxy |
| `npm run build` | Production build into `dist/` |
| `npm run preview` | Serve the production build locally |

## Screens

| Route | Screen |
|---|---|
| `#/overview` | Totals, active jobs, single lookup, recent jobs |
| `#/jobs` | All jobs with status filter |
| `#/jobs/<jobId>` | Job detail: progress, counters, records, resume/cancel |
| `#/results?job=<jobId>` | Results explorer: search, filters, pagination, export |

Routing is hash-based so the built bundle works from any static host without
server rewrite rules, and so a job view can be bookmarked or linked.

## Source layout

```
src/
  api.js               fetch wrapper, error flattening, endpoint map
  format.js            date/number/status formatting helpers
  useHashRoute.js      hash router
  components/
    ui.jsx             status pill, progress, alert, empty state, overlay
    NewJobDialog.jsx   batch creation with inline validation
    CarrierDrawer.jsx  full carrier record
    ResultsTable.jsx   results table + pagination footer
  pages/
    OverviewPage.jsx
    JobsPage.jsx
    JobDetailPage.jsx
    ResultsPage.jsx
  styles.css           design tokens + component styles
```

## Behaviour worth knowing

* **Polling stops when nothing is in progress.** The shell refreshes every 5 s
  only while a job is queued/running; the job detail page polls every 3 s while
  running and 15 s while paused, and stops entirely once the job is terminal.
* **Stale responses cannot overwrite fresh state.** Every request carries a
  sequence number; only the newest response is applied.
* **Results are paginated on the server** (50 per page) with search, lookup
  status and business-role filters, so a 5,000-record job stays responsive.
* **Export is a direct download** of the backend's full JSON — the UI never
  truncates or reshapes exported data.
* Validation runs before submit and again on the server; the server's message is
  shown inline when it rejects a job.

## Production build

```bash
npm run build
```

Serve `dist/` from any static server and reverse-proxy `/api` and `/health` to
the FastAPI service (recommended — keeps everything same-origin). If you must
call a different origin directly, set `VITE_API_BASE_URL` at build time and add
that exact origin to the backend's `CORS_ALLOW_ORIGINS`.

## Data interpretation

Carrier role, authority and insurance labels are normalized from provider data.
Active authority drives the carrier/broker classification; historical authority
is labelled separately and never presented as current. A returned insurance
filing is not proof of currently effective coverage, and an empty filing list is
not proof of no coverage. Verify authority and insurance with FMCSA before
dispatch.
