import { useCallback, useEffect, useRef, useState } from "react";
import { Download, Search, X } from "lucide-react";
import { endpoints } from "../api.js";
import { formatDateTime, number, STATUS_LABELS } from "../format.js";
import { Busy, Notice, Stamp, Void } from "../components/ui.jsx";
import ResultsTable, { LedgerFooter } from "../components/ResultsTable.jsx";
import CarrierDrawer from "../components/CarrierDrawer.jsx";

const PAGE_SIZE = 50;

const LOOKUP_FILTERS = [
  { value: "all", label: "Any lookup status" },
  { value: "success", label: "Successful" },
  { value: "not_found", label: "Not found" },
  { value: "error", label: "Failed" },
  { value: "rate_limited", label: "Rate limited" }
];

const ROLE_FILTERS = [
  { value: "all", label: "Any business role" },
  { value: "carrier", label: "Carrier — active authority" },
  { value: "broker", label: "Broker — active authority" },
  { value: "both", label: "Carrier and broker" },
  { value: "pending_carrier", label: "Carrier — authority pending" },
  { value: "pending_broker", label: "Broker — authority pending" },
  { value: "pending_both", label: "Both — authority pending" },
  { value: "historical_carrier", label: "Historical carrier" },
  { value: "historical_broker", label: "Historical broker" },
  { value: "historical_both", label: "Historical carrier and broker" },
  { value: "unclassified", label: "Unclassified" }
];

export default function ResultsPage({ jobs, initialJobId, onOpenJob }) {
  const [jobId, setJobId] = useState(initialJobId || jobs[0]?.job_id || "");
  const [records, setRecords] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [lookupStatus, setLookupStatus] = useState("all");
  const [role, setRole] = useState("all");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);

  const seq = useRef(0);
  const selected = jobs.find((job) => job.job_id === jobId) || null;

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebounced(query.trim());
      setOffset(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    setOffset(0);
  }, [lookupStatus, role, jobId]);

  const load = useCallback(async () => {
    if (!jobId) {
      setRecords([]);
      setTotal(0);
      return;
    }
    const mine = ++seq.current;
    setLoading(true);
    try {
      const data = await endpoints.jobResults(jobId, {
        limit: PAGE_SIZE,
        offset,
        q: debounced || undefined,
        status: lookupStatus,
        classification: role
      });
      if (mine !== seq.current) return;
      setRecords(data.results || []);
      setTotal(data.total || 0);
      setError("");
    } catch (err) {
      if (mine !== seq.current) return;
      setError(err.message);
      setRecords([]);
      setTotal(0);
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, [jobId, offset, debounced, lookupStatus, role]);

  useEffect(() => {
    load();
  }, [load]);

  const hasFilters = Boolean(debounced) || lookupStatus !== "all" || role !== "all";

  function clearFilters() {
    setQuery("");
    setLookupStatus("all");
    setRole("all");
  }

  return (
    <>
      {error ? (
        <Notice tone="bad" title="Could not load records">
          {error}
        </Notice>
      ) : null}

      <section>
        <div className="sect">
          <div>
            <h2>Carrier records</h2>
            <div className="sect-sub">
              {selected ? (
                <>
                  MC {number(selected.start_mc)}–{number(selected.end_mc)} · created{" "}
                  {formatDateTime(selected.created_at)}
                </>
              ) : (
                "Choose a batch to browse its records"
              )}
            </div>
          </div>
          <div className="sect-tools">
            <select
              aria-label="Batch"
              value={jobId}
              onChange={(event) => setJobId(event.target.value)}
              style={{ width: "auto", minWidth: 230 }}
            >
              <option value="">Select a batch</option>
              {jobs.map((job) => (
                <option key={job.job_id} value={job.job_id}>
                  MC {job.start_mc}–{job.end_mc} · {STATUS_LABELS[job.status] || job.status}
                </option>
              ))}
            </select>
            {selected ? (
              <button className="btn btn-sm" onClick={() => onOpenJob(selected.job_id)}>
                Open batch
              </button>
            ) : null}
            {jobId ? (
              <a className="btn btn-sm" href={endpoints.downloadUrl(jobId)} download>
                <Download size={13} aria-hidden="true" />
                Export
              </a>
            ) : (
              <button className="btn btn-sm" disabled>
                <Download size={13} aria-hidden="true" />
                Export
              </button>
            )}
          </div>
        </div>

        {selected ? (
          <div className="sect-tools" style={{ marginTop: 9 }}>
            <Stamp status={selected.status} />
            <span className="hint">
              {number(selected.successful)} found · {number(selected.not_found)} not found ·{" "}
              {number(selected.failed)} failed
            </span>
          </div>
        ) : null}

        <div className="sect-tools" style={{ marginTop: 12 }}>
          <div style={{ position: "relative", flex: "1 1 230px", minWidth: 180 }}>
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
              placeholder="MC, USDOT or company"
              aria-label="Search records"
              disabled={!jobId}
              style={{ paddingLeft: 27 }}
            />
          </div>
          <select
            aria-label="Lookup status"
            value={lookupStatus}
            onChange={(event) => setLookupStatus(event.target.value)}
            disabled={!jobId}
            style={{ width: "auto" }}
          >
            {LOOKUP_FILTERS.map((filter) => (
              <option key={filter.value} value={filter.value}>
                {filter.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Business role"
            value={role}
            onChange={(event) => setRole(event.target.value)}
            disabled={!jobId}
            style={{ width: "auto" }}
          >
            {ROLE_FILTERS.map((filter) => (
              <option key={filter.value} value={filter.value}>
                {filter.label}
              </option>
            ))}
          </select>
          {hasFilters ? (
            <button className="btn btn-sm btn-quiet" onClick={clearFilters}>
              <X size={12} aria-hidden="true" />
              Clear
            </button>
          ) : null}
          <span className="hint" style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            {loading ? <Busy label="Loading" /> : null}
            {loading ? "" : `${number(total)} records`}
          </span>
        </div>

        <div style={{ marginTop: 8 }}>
          {jobId ? (
            <>
              <ResultsTable
                records={records}
                loading={loading}
                onOpen={setDetail}
                emptyTitle={hasFilters ? "No records match these filters" : "No records yet"}
                emptyText={
                  hasFilters
                    ? "Try a different search or filter."
                    : "This batch has not produced any records yet."
                }
                emptyAction={
                  hasFilters ? (
                    <button className="btn btn-sm" onClick={clearFilters}>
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
            </>
          ) : (
            <Void title="No batch selected">
              Pick a batch above to browse the carrier records it produced.
            </Void>
          )}
        </div>
      </section>

      {detail ? <CarrierDrawer record={detail} onClose={() => setDetail(null)} /> : null}
    </>
  );
}
