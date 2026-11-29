import { useCallback, useEffect, useRef, useState } from "react";
import { Ban, Download, Play, Search, X } from "lucide-react";
import { endpoints } from "../api.js";
import {
  ACTIVE_JOB_STATUSES,
  TERMINAL_JOB_STATUSES,
  elapsedSeconds,
  estimateRemaining,
  formatDateTime,
  formatDuration,
  number,
  percent
} from "../format.js";
import { Busy, Copyable, Notice, Stamp } from "../components/ui.jsx";
import ResultsTable, { LedgerFooter } from "../components/ResultsTable.jsx";
import CarrierDrawer from "../components/CarrierDrawer.jsx";
import { useToast } from "../useToasts.jsx";

const POLL_ACTIVE = 3000;
const POLL_IDLE = 15000;
const PAGE_SIZE = 50;

const STATUS_FILTERS = [
  { value: "all", label: "All records" },
  { value: "success", label: "Successful" },
  { value: "not_found", label: "Not found" },
  { value: "error", label: "Failed" },
  { value: "rate_limited", label: "Rate limited" }
];

export default function JobDetailPage({ jobId, onBack, onOpenResults, onJobChanged }) {
  const toast = useToast();
  const [job, setJob] = useState(null);
  const [records, setRecords] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [acting, setActing] = useState("");
  const [detail, setDetail] = useState(null);
  const [, setTick] = useState(0);

  const seq = useRef(0);

  useEffect(() => {
    seq.current += 1;
    setJob(null);
    setRecords([]);
    setTotal(0);
    setOffset(0);
    setQuery("");
    setDebounced("");
    setStatusFilter("all");
    setLoading(true);
    setError("");
  }, [jobId]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebounced(query.trim());
      setOffset(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [query]);

  const load = useCallback(
    async ({ silent = false } = {}) => {
      const mine = ++seq.current;
      try {
        const [jobData, resultsData] = await Promise.all([
          endpoints.job(jobId),
          endpoints.jobResults(jobId, {
            limit: PAGE_SIZE,
            offset,
            q: debounced || undefined,
            status: statusFilter
          })
        ]);
        if (mine !== seq.current) return;
        setJob(jobData);
        setRecords(resultsData.results || []);
        setTotal(resultsData.total || 0);
        setError("");
      } catch (err) {
        if (mine !== seq.current) return;
        setError(err.message);
      } finally {
        if (mine === seq.current) setLoading(false);
      }
    },
    [jobId, offset, debounced, statusFilter]
  );

  useEffect(() => {
    load();
  }, [load]);

  // Poll while the job can still change; stop dead once it is terminal.
  useEffect(() => {
    if (!job || TERMINAL_JOB_STATUSES.has(job.status)) return undefined;
    const delay = ACTIVE_JOB_STATUSES.has(job.status) ? POLL_ACTIVE : POLL_IDLE;
    const timer = setTimeout(() => load({ silent: true }), delay);
    return () => clearTimeout(timer);
  }, [job, load]);

  // Re-render once a second so the elapsed/ETA readouts stay live between polls.
  useEffect(() => {
    if (!job || job.status !== "running") return undefined;
    const timer = setInterval(() => setTick((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [job]);

  async function runAction(kind) {
    setActing(kind);
    setActionError("");
    try {
      if (kind === "resume") {
        await endpoints.resumeJob(jobId);
        toast("Batch resumed");
      } else {
        await endpoints.cancelJob(jobId);
        toast("Cancelling batch");
      }
      await load({ silent: true });
      onJobChanged?.();
    } catch (err) {
      setActionError(err.message);
    } finally {
      setActing("");
    }
  }

  if (!job) {
    return error ? (
      <>
        <Notice tone="bad" title="Cannot open this batch">
          {error}
        </Notice>
        <button className="btn btn-sm" onClick={onBack} style={{ alignSelf: "flex-start" }}>
          Back to batches
        </button>
      </>
    ) : (
      <div className="skel-row" aria-live="polite">
        <span className="skel" style={{ width: 120 }} />
        <span className="skel" style={{ width: 220 }} />
      </div>
    );
  }

  const canResume = ["paused", "failed", "cancelled"].includes(job.status);
  const canCancel = ACTIVE_JOB_STATUSES.has(job.status) || job.status === "paused";
  const hasFilters = Boolean(debounced) || statusFilter !== "all";
  const elapsed = elapsedSeconds(job.started_at, job.finished_at);
  const eta = estimateRemaining(job);

  return (
    <>
      <div className="job-head">
        <div style={{ minWidth: 0 }}>
          <div className="crumb">
            <button onClick={onBack}>Batches</button>
            <span aria-hidden="true">/</span>
            <span>details</span>
          </div>
          <div className="job-title">
            MC {number(job.start_mc)}–{number(job.end_mc)}
          </div>
          <div className="job-meta">
            <Stamp status={job.status} />
            <Copyable value={job.job_id} label="job id" />
            <span className="sep">|</span>
            <span>{job.request_delay_seconds}s delay</span>
            {job.resume_count ? (
              <>
                <span className="sep">|</span>
                <span>resumed {job.resume_count}×</span>
              </>
            ) : null}
          </div>
        </div>

        <div className="sect-tools">
          <a className="btn btn-sm" href={endpoints.downloadUrl(jobId)} download>
            <Download size={13} aria-hidden="true" />
            Download JSON
          </a>
          <button className="btn btn-sm" onClick={() => onOpenResults(jobId)}>
            Results explorer
          </button>
          {canResume ? (
            <button
              className="btn btn-sm btn-solid"
              onClick={() => runAction("resume")}
              disabled={Boolean(acting)}
            >
              {acting === "resume" ? <Busy label="Resuming" /> : <Play size={13} aria-hidden="true" />}
              Resume
            </button>
          ) : null}
          {canCancel ? (
            <button
              className="btn btn-sm btn-danger"
              onClick={() => runAction("cancel")}
              disabled={Boolean(acting)}
            >
              {acting === "cancel" ? <Busy label="Cancelling" /> : <Ban size={13} aria-hidden="true" />}
              Cancel
            </button>
          ) : null}
        </div>
      </div>

      {error ? (
        <Notice tone="bad" title="Could not refresh">
          {error}
        </Notice>
      ) : null}
      {actionError ? (
        <Notice tone="bad" title="That action did not go through" onDismiss={() => setActionError("")}>
          {actionError}
        </Notice>
      ) : null}

      {job.status === "paused" ? (
        <Notice tone="warn" title="Paused">
          {job.paused_reason || "Completed records are saved. Resume to continue."}
        </Notice>
      ) : null}
      {job.status === "failed" ? (
        <Notice tone="bad" title="Stopped on an error">
          {job.error || "Resume to continue from the records already saved."}
        </Notice>
      ) : null}
      {job.status === "cancelled" ? (
        <Notice tone="info" title="Cancelled">
          {number(job.processed)} of {number(job.total)} numbers were processed before cancellation.
        </Notice>
      ) : null}

      <section>
        <div className="figures">
          <div className="figure">
            <dt>Progress</dt>
            <dd style={{ fontSize: "var(--fs-20)", paddingTop: 5 }}>
              {percent(job.processed, job.total)}%
            </dd>
            <div className="meter-bar" style={{ marginTop: 5 }}>
              <div
                className={`meter-fill ${
                  job.status === "paused" ? "paused" : job.status === "completed" ? "done" : ""
                }`}
                style={{ width: `${percent(job.processed, job.total)}%` }}
              />
            </div>
            <span className="figure-note">
              {number(job.processed)} of {number(job.total)}
            </span>
          </div>
          <div className="figure">
            <dt>Found</dt>
            <dd className="ok" style={{ color: "var(--stamp-active)" }}>
              {number(job.successful)}
            </dd>
          </div>
          <div className="figure">
            <dt>Not found</dt>
            <dd>{number(job.not_found)}</dd>
          </div>
          <div className={`figure ${job.failed ? "bad" : ""}`}>
            <dt>Failed</dt>
            <dd>{number(job.failed)}</dd>
          </div>
          <div className="figure">
            <dt>Elapsed</dt>
            <dd style={{ fontSize: "var(--fs-16)" }}>{formatDuration(elapsed)}</dd>
            {job.status === "running" && eta ? (
              <span className="figure-note">~{formatDuration(eta)} left</span>
            ) : (
              <span className="figure-note">{job.status === "running" ? "measuring…" : ""}</span>
            )}
          </div>
        </div>
        <div className="defs" style={{ marginTop: 12 }}>
          <div className="def">
            <span>Created</span>
            <b>{formatDateTime(job.created_at)}</b>
          </div>
          <div className="def">
            <span>Started</span>
            <b>{formatDateTime(job.started_at)}</b>
          </div>
          <div className="def">
            <span>Finished</span>
            <b>{formatDateTime(job.finished_at)}</b>
          </div>
          <div className="def">
            <span>Last MC</span>
            <b className="mono">{job.current_mc ? number(job.current_mc) : "—"}</b>
          </div>
        </div>
      </section>

      <section>
        <div className="sect">
          <div>
            <h2>Records</h2>
            <div className="sect-sub">
              {loading ? "Loading…" : `${number(total)} matching`} · page of {PAGE_SIZE}
            </div>
          </div>
          <div className="sect-tools">
            <div className="search-input" style={{ position: "relative", minWidth: 210 }}>
              <Search
                size={13}
                aria-hidden="true"
                style={{
                  position: "absolute",
                  left: 9,
                  top: "50%",
                  transform: "translateY(-50%)",
                  color: "var(--ink-3)",
                  pointerEvents: "none"
                }}
              />
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="MC, DOT or company"
                aria-label="Search records in this batch"
                style={{ paddingLeft: 27 }}
              />
            </div>
            <select
              aria-label="Filter by lookup status"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setOffset(0);
              }}
              style={{ width: "auto" }}
            >
              {STATUS_FILTERS.map((filter) => (
                <option key={filter.value} value={filter.value}>
                  {filter.label}
                </option>
              ))}
            </select>
            {hasFilters ? (
              <button
                className="btn btn-sm btn-quiet"
                onClick={() => {
                  setQuery("");
                  setStatusFilter("all");
                }}
              >
                <X size={12} aria-hidden="true" />
                Clear
              </button>
            ) : null}
          </div>
        </div>

        <ResultsTable
          records={records}
          loading={loading}
          onOpen={setDetail}
          emptyTitle={
            hasFilters
              ? "No records match these filters"
              : job.status === "queued"
                ? "Waiting to start"
                : "No records yet"
          }
          emptyText={
            hasFilters
              ? "Try a different search or status."
              : job.status === "queued"
                ? "Records appear as soon as this batch starts."
                : "Records are written as each MC number is looked up."
          }
          emptyAction={
            hasFilters ? (
              <button
                className="btn btn-sm"
                onClick={() => {
                  setQuery("");
                  setStatusFilter("all");
                }}
              >
                Clear filters
              </button>
            ) : undefined
          }
        />
        <LedgerFooter
          total={total}
          offset={offset}
          pageSize={PAGE_SIZE}
          onPage={(next) => setOffset(Math.max(0, next))}
        />
      </section>

      {detail ? <CarrierDrawer record={detail} onClose={() => setDetail(null)} /> : null}
    </>
  );
}
