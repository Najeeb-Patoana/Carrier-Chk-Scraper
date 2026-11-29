import { useMemo, useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { endpoints } from "../api.js";
import { formatDateTime, number, percent, relativeTime } from "../format.js";
import { Busy, Figure, Meter, Notice, Stamp, Void } from "../components/ui.jsx";
import CarrierDrawer from "../components/CarrierDrawer.jsx";

const ACTIVE = new Set(["running", "queued", "paused"]);

export default function OverviewPage({ stats, jobs, loading, onOpenJob, onNewJob }) {
  const [mc, setMc] = useState("");
  const [busy, setBusy] = useState(false);
  const [lookupError, setLookupError] = useState("");
  const [result, setResult] = useState(null);
  const [detail, setDetail] = useState(null);

  const activeJobs = useMemo(() => jobs.filter((job) => ACTIVE.has(job.status)), [jobs]);
  const recent = useMemo(() => jobs.slice(0, 6), [jobs]);
  const pausedJob = useMemo(() => jobs.find((job) => job.status === "paused"), [jobs]);

  const successRate = useMemo(() => {
    const done = stats.successful + stats.not_found + stats.failed_records;
    if (!done) return null;
    return Math.round((stats.successful / done) * 100);
  }, [stats]);

  async function runLookup(event) {
    event.preventDefault();
    if (!mc.trim()) return;
    setBusy(true);
    setResult(null);
    setLookupError("");
    try {
      setResult(await endpoints.lookup(mc.trim()));
    } catch (err) {
      setLookupError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section aria-label="Totals across all batches">
        <div className="figures">
          <Figure label="Batches" value={number(stats.jobs)} note="all time" />
          <Figure
            label="In progress"
            value={number(stats.running + stats.queued)}
            note={`${number(stats.running)} running`}
          />
          <Figure
            label="Paused"
            value={number(stats.paused)}
            note={stats.paused ? "waiting on you" : "none"}
            tone={stats.paused ? "warn" : undefined}
          />
          <Figure label="Completed" value={number(stats.completed)} note="finished" />
          <Figure label="Records" value={number(stats.records_processed)} note="looked up" />
          <Figure
            label="Failed"
            value={number(stats.failed_records)}
            note={successRate !== null ? `${successRate}% success` : "no data"}
            tone={stats.failed_records ? "bad" : undefined}
          />
        </div>
      </section>

      <div className="split">
        <div className="column">
          <section>
            <div className="sect">
              <div>
                <h2>Active batches</h2>
                <div className="sect-sub">Running, queued or paused</div>
              </div>
              <div className="sect-tools">
                <button className="btn btn-sm" onClick={onNewJob}>
                  New batch
                </button>
              </div>
            </div>

            {activeJobs.length ? (
              <div className="ledger-wrap">
                <table className="ledger">
                  <thead>
                    <tr>
                      <th>MC range</th>
                      <th>Status</th>
                      <th style={{ minWidth: 150 }}>Progress</th>
                      <th className="acts">
                        <span className="visually-hidden">Open</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeJobs.map((job) => (
                      <tr
                        key={job.job_id}
                        className="clickable"
                        onClick={() => onOpenJob(job.job_id)}
                        tabIndex={0}
                        onKeyDown={(event) => {
                          if (event.key === "Enter") onOpenJob(job.job_id);
                        }}
                      >
                        <td>
                          <span className="id">
                            {number(job.start_mc)}–{number(job.end_mc)}
                          </span>
                          <span className="sub">{number(job.total)} numbers</span>
                        </td>
                        <td>
                          <Stamp status={job.status} />
                        </td>
                        <td>
                          <Meter processed={job.processed} total={job.total} status={job.status} />
                        </td>
                        <td className="acts">
                          <ArrowRight size={13} className="muted" aria-hidden="true" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Void
                title={loading ? "Loading batches…" : "Nothing running"}
                action={
                  !loading ? (
                    <button className="btn btn-sm" onClick={onNewJob}>
                      Start a batch lookup
                    </button>
                  ) : undefined
                }
              >
                {loading ? null : "Every batch is finished. Submit an MC range to start a new one."}
              </Void>
            )}
          </section>

          <section>
            <div className="sect">
              <div>
                <h2>Recent batches</h2>
                <div className="sect-sub">Newest first</div>
              </div>
            </div>
            {recent.length ? (
              <div className="ledger-wrap">
                <table className="ledger">
                  <thead>
                    <tr>
                      <th>MC range</th>
                      <th>Status</th>
                      <th className="num">Done</th>
                      <th className="num">Found</th>
                      <th className="num">Failed</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recent.map((job) => (
                      <tr
                        key={job.job_id}
                        className="clickable"
                        onClick={() => onOpenJob(job.job_id)}
                        tabIndex={0}
                        onKeyDown={(event) => {
                          if (event.key === "Enter") onOpenJob(job.job_id);
                        }}
                      >
                        <td>
                          <span className="id">
                            {number(job.start_mc)}–{number(job.end_mc)}
                          </span>
                          <span className="sub">
                            {percent(job.processed, job.total)}% of {number(job.total)}
                          </span>
                        </td>
                        <td>
                          <Stamp status={job.status} />
                        </td>
                        <td className="num">{number(job.processed)}</td>
                        <td className="num ok">{number(job.successful)}</td>
                        <td className={`num ${job.failed ? "bad" : ""}`}>{number(job.failed)}</td>
                        <td className="mono" style={{ fontSize: 11, color: "var(--ink-3)" }}>
                          {formatDateTime(job.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              !loading && (
                <Void title="No batches yet">Batches you create will be listed here.</Void>
              )
            )}
          </section>
        </div>

        <div className="column">
          <section>
            <div className="sect">
              <div>
                <h2>Look up one MC</h2>
                <div className="sect-sub">A one-off check, not saved</div>
              </div>
            </div>
            <form onSubmit={runLookup} className="field" style={{ marginTop: 12 }}>
              <label htmlFor="quick-mc">MC number</label>
              <div style={{ display: "flex", gap: 6 }}>
                <input
                  id="quick-mc"
                  className="mono"
                  inputMode="numeric"
                  autoComplete="off"
                  value={mc}
                  onChange={(event) => setMc(event.target.value.replace(/\D/g, ""))}
                  placeholder="658900"
                />
                <button className="btn btn-solid" disabled={busy || !mc} style={{ minWidth: 88 }}>
                  {busy ? <Busy label="Looking up" /> : <Search size={13} aria-hidden="true" />}
                  {busy ? "" : "Look up"}
                </button>
              </div>
            </form>

            <div style={{ marginTop: 12 }}>
              {lookupError ? (
                <Notice tone="bad" title="Lookup failed">
                  {lookupError}
                </Notice>
              ) : null}

              {result && result.lookup_status === "success" ? (
                <div className="receipt">
                  <div className="receipt-row">
                    <span>MC {result.mc_number}</span>
                    <b>{result.dot_number ? `DOT ${result.dot_number}` : "—"}</b>
                  </div>
                  <div className="receipt-rule" />
                  <div className="receipt-row">
                    <span>Company</span>
                    <b style={{ fontFamily: "var(--font-ui)", textAlign: "right" }}>
                      {result.company?.legal_name || "—"}
                    </b>
                  </div>
                  <div className="receipt-row">
                    <span>Role</span>
                    <b style={{ fontFamily: "var(--font-ui)", textAlign: "right" }}>
                      {result.business_classification?.display_label || "Unclassified"}
                    </b>
                  </div>
                  <div className="receipt-row">
                    <span>Insurance</span>
                    <b
                      style={{
                        fontFamily: "var(--font-ui)",
                        textAlign: "right",
                        fontWeight: 400
                      }}
                    >
                      {result.insurance?.display_label || "—"}
                    </b>
                  </div>
                  <button
                    className="btn btn-sm"
                    style={{ alignSelf: "flex-start", marginTop: 4 }}
                    onClick={() => setDetail(result)}
                  >
                    Open full record
                  </button>
                </div>
              ) : null}

              {result && result.lookup_status !== "success" ? (
                <Notice tone="warn" title={`MC ${result.mc_number} not found`}>
                  The provider returned no carrier record for this number.
                </Notice>
              ) : null}

              {!result && !lookupError ? (
                <p className="hint">
                  Use a batch instead when you need the records kept.
                </p>
              ) : null}
            </div>
          </section>

          {pausedJob ? (
            <section>
              <div className="sect">
                <div>
                  <h2>Needs attention</h2>
                </div>
              </div>
              <div style={{ marginTop: 12 }}>
                <Notice tone="warn" title={`Batch ${number(pausedJob.start_mc)}–${number(pausedJob.end_mc)} is paused`}>
                  {pausedJob.paused_reason || "Resume it to continue from the saved records."}
                </Notice>
                <button
                  className="btn btn-sm"
                  style={{ marginTop: 8 }}
                  onClick={() => onOpenJob(pausedJob.job_id)}
                >
                  Open batch
                </button>
              </div>
            </section>
          ) : null}

          <section>
            <div className="sect">
              <div>
                <h2>Provider</h2>
                <div className="sect-sub">CarrierCHK lookups</div>
              </div>
            </div>
            <div className="defs" style={{ marginTop: 12 }}>
              <div className="def">
                <span>Rate-limited records</span>
                <b className="mono">{number(stats.rate_limited)}</b>
              </div>
              <div className="def">
                <span>Records available</span>
                <b className="mono">{number(stats.successful + stats.not_found)}</b>
              </div>
              <div className="def">
                <span>Last batch update</span>
                <b>{relativeTime(jobs[0]?.updated_at)}</b>
              </div>
            </div>
          </section>
        </div>
      </div>

      {detail ? <CarrierDrawer record={detail} onClose={() => setDetail(null)} /> : null}
    </>
  );
}
