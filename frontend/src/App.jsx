import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Command, LayoutDashboard, ListOrdered, Plus, Table2 } from "lucide-react";
import { endpoints } from "./api.js";
import { ACTIVE_JOB_STATUSES, number } from "./format.js";
import { Notice } from "./components/ui.jsx";
import CommandPalette from "./components/CommandPalette.jsx";
import NewJobDialog from "./components/NewJobDialog.jsx";
import OverviewPage from "./pages/OverviewPage.jsx";
import JobsPage from "./pages/JobsPage.jsx";
import JobDetailPage from "./pages/JobDetailPage.jsx";
import ResultsPage from "./pages/ResultsPage.jsx";
import { useHashRoute } from "./useHashRoute.js";
import { ToastProvider, useToast } from "./useToasts.jsx";

const POLL_MS = 5000;

const EMPTY_STATS = {
  jobs: 0,
  queued: 0,
  running: 0,
  paused: 0,
  completed: 0,
  failed: 0,
  cancelled: 0,
  records_processed: 0,
  successful: 0,
  not_found: 0,
  failed_records: 0,
  rate_limited: 0
};

const TITLES = {
  overview: ["Overview", "Totals and what is running now"],
  jobs: ["Batches", "Every submitted MC range"],
  job: ["Batch detail", "Progress, records and recovery"],
  results: ["Results", "Carrier records by batch"]
};

function Shell() {
  const [route, navigate] = useHashRoute();
  const { page, jobId, resultsJobId } = route;

  const [jobs, setJobs] = useState([]);
  const [stats, setStats] = useState(EMPTY_STATS);
  const [health, setHealth] = useState("checking");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showNewJob, setShowNewJob] = useState(false);
  const [showPalette, setShowPalette] = useState(false);
  const toast = useToast();

  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [jobsData, statsData] = await Promise.all([endpoints.jobs(), endpoints.stats()]);
      if (!alive.current) return;
      setJobs(jobsData.jobs || []);
      setStats({ ...EMPTY_STATS, ...(statsData || {}) });
      setHealth("online");
      setError("");
    } catch (err) {
      if (!alive.current) return;
      setHealth("offline");
      setError(err.message);
    } finally {
      if (alive.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const hasActive = useMemo(
    () => jobs.some((job) => ACTIVE_JOB_STATUSES.has(job.status)),
    [jobs]
  );

  useEffect(() => {
    if (!hasActive) return undefined;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [hasActive, refresh]);

  const openJob = useCallback((id) => navigate("job", { jobId: id }), [navigate]);

  const handleCreated = useCallback(
    (job) => {
      setShowNewJob(false);
      toast(`Batch created for MC ${number(job.start_mc)}–${number(job.end_mc)}`);
      refresh();
      openJob(job.job_id);
    },
    [openJob, refresh, toast]
  );

  // Global shortcuts: Ctrl/⌘+K palette, Ctrl/⌘+J new batch, g then o/j/r to move.
  useEffect(() => {
    let pendingG = false;
    let gTimer = null;

    function onKey(event) {
      const target = event.target;
      const typing =
        target instanceof HTMLElement &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setShowPalette((open) => !open);
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "j") {
        event.preventDefault();
        setShowNewJob(true);
        return;
      }
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;

      if (event.key === "g") {
        pendingG = true;
        clearTimeout(gTimer);
        gTimer = setTimeout(() => {
          pendingG = false;
        }, 900);
        return;
      }
      if (pendingG) {
        pendingG = false;
        clearTimeout(gTimer);
        if (event.key === "o") navigate("overview");
        if (event.key === "j") navigate("jobs");
        if (event.key === "r") navigate("results");
      }
    }

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      clearTimeout(gTimer);
    };
  }, [navigate]);

  const [title, subtitle] = TITLES[page] || TITLES.overview;

  return (
    <div className="shell">
      <aside className="rail">
        <div className="rail-mark">
          <b>Carrier</b>
          <span>Lookup</span>
        </div>

        <nav className="rail-nav" aria-label="Sections">
          <button
            className="rail-link"
            aria-current={page === "overview" ? "page" : undefined}
            onClick={() => navigate("overview")}
          >
            <LayoutDashboard size={14} aria-hidden="true" />
            Overview
          </button>
          <button
            className="rail-link"
            aria-current={page === "jobs" || page === "job" ? "page" : undefined}
            onClick={() => navigate("jobs")}
          >
            <ListOrdered size={14} aria-hidden="true" />
            Batches
            <span className="count">{number(jobs.length)}</span>
          </button>
          <button
            className="rail-link"
            aria-current={page === "results" ? "page" : undefined}
            onClick={() => navigate("results")}
          >
            <Table2 size={14} aria-hidden="true" />
            Results
          </button>
        </nav>

        <div className="rail-foot">
          <button className="btn btn-sm btn-solid" onClick={() => setShowNewJob(true)}>
            <Plus size={13} aria-hidden="true" />
            New batch
          </button>
          <button className="rail-link" onClick={() => setShowPalette(true)} style={{ paddingLeft: 9 }}>
            <Command size={14} aria-hidden="true" />
            Commands
            <span className="count">K</span>
          </button>
          <div className={`conn ${health}`}>
            <i aria-hidden="true" />
            <span>
              API {health === "online" ? "connected" : health === "offline" ? "offline" : "checking"}
            </span>
          </div>
        </div>
      </aside>

      <div className="main">
        <header className="masthead">
          <div>
            <h1>{title}</h1>
            <p>{subtitle}</p>
          </div>
          <div className="masthead-actions">
            <button className="btn btn-sm" onClick={() => setShowPalette(true)} title="Command palette (Ctrl+K)">
              <Command size={13} aria-hidden="true" />
              <span className="label">Search</span>
              <kbd>K</kbd>
            </button>
            <button className="btn btn-sm" onClick={() => setShowNewJob(true)}>
              <Plus size={13} aria-hidden="true" />
              <span className="label">New batch</span>
            </button>
          </div>
        </header>

        <main className="sheet">
          {health === "offline" && page !== "job" ? (
            <Notice tone="bad" title="The lookup service is unreachable">
              {error || "Start the backend and this page will reconnect on its own."}
            </Notice>
          ) : null}

          {page === "overview" ? (
            <OverviewPage
              stats={stats}
              jobs={jobs}
              loading={loading}
              error=""
              onOpenJob={openJob}
              onNewJob={() => setShowNewJob(true)}
            />
          ) : null}

          {page === "jobs" ? (
            <JobsPage
              jobs={jobs}
              loading={loading}
              error=""
              onOpenJob={openJob}
              onNewJob={() => setShowNewJob(true)}
            />
          ) : null}

          {page === "job" && jobId ? (
            <JobDetailPage
              key={jobId}
              jobId={jobId}
              onBack={() => navigate("jobs")}
              onOpenResults={(id) => navigate("results", { resultsJobId: id })}
              onJobChanged={refresh}
            />
          ) : null}

          {page === "results" ? (
            <ResultsPage
              key={resultsJobId || "results"}
              jobs={jobs}
              initialJobId={resultsJobId}
              onOpenJob={openJob}
            />
          ) : null}
        </main>
      </div>

      <NewJobDialog
        open={showNewJob}
        onClose={() => setShowNewJob(false)}
        onCreated={handleCreated}
      />

      <CommandPalette
        open={showPalette}
        onClose={() => setShowPalette(false)}
        jobs={jobs}
        onNavigate={navigate}
        onNewJob={() => setShowNewJob(true)}
        onOpenJob={openJob}
      />
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <Shell />
    </ToastProvider>
  );
}
