import { useMemo, useState } from "react";
import { ArrowRight, Download } from "lucide-react";
import { endpoints } from "../api.js";
import { formatDateTime, number, percent, relativeTime, STATUS_LABELS } from "../format.js";
import { Notice, SkeletonRows, Stamp, Void } from "../components/ui.jsx";

const FILTERS = ["all", "running", "queued", "paused", "completed", "failed", "cancelled"];

export default function JobsPage({ jobs, loading, error, onOpenJob, onNewJob }) {
  const [status, setStatus] = useState("all");
  const [sort, setSort] = useState("created");

  const counts = useMemo(() => {
    const map = { all: jobs.length };
    jobs.forEach((job) => {
      map[job.status] = (map[job.status] || 0) + 1;
    });
    return map;
  }, [jobs]);

  const visible = useMemo(() => {
    const filtered = status === "all" ? jobs : jobs.filter((job) => job.status === status);
    const copy = [...filtered];
    if (sort === "progress") {
      copy.sort((a, b) => percent(b.processed, b.total) - percent(a.processed, a.total));
    } else if (sort === "range") {
      copy.sort((a, b) => Number(b.total || 0) - Number(a.total || 0));
    } else {
      copy.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    }
    return copy;
  }, [jobs, status, sort]);

  return (
    <>
      {error ? (
        <Notice tone="bad" title="Cannot load jobs">
          {error}
        </Notice>
      ) : null}

      <section>
        <div className="sect">
          <div>
            <h2>All batches</h2>
            <div className="sect-sub">
              {status === "all"
                ? `${number(jobs.length)} batches`
                : `${number(visible.length)} ${STATUS_LABELS[status]?.toLowerCase() || status}`}
            </div>
          </div>
          <div className="sect-tools">
            <select
              aria-label="Sort batches"
              value={sort}
              onChange={(event) => setSort(event.target.value)}
              style={{ width: "auto" }}
            >
              <option value="created">Newest first</option>
              <option value="progress">Most complete</option>
              <option value="range">Largest range</option>
            </select>
          </div>
        </div>

        <div
          className="sect-tools"
          style={{ marginTop: 9 }}
          role="group"
          aria-label="Filter by status"
        >
          {FILTERS.map((key) => (
            <button
              key={key}
              type="button"
              className={`btn btn-sm ${status === key ? "btn-solid" : "btn-quiet"}`}
              aria-pressed={status === key}
              onClick={() => setStatus(key)}
            >
              {key === "all" ? "All" : STATUS_LABELS[key]}
              <span className="mono" style={{ opacity: 0.6, fontSize: 10 }}>
                {number(counts[key] || 0)}
              </span>
            </button>
          ))}
        </div>

        <div style={{ marginTop: 12 }}>
          {loading && !jobs.length ? (
            <SkeletonRows rows={7} columns={6} />
          ) : visible.length ? (
            <div className="ledger-wrap">
              <table className="ledger">
                <thead>
                  <tr>
                    <th>MC range</th>
                    <th>Status</th>
                    <th style={{ minWidth: 170 }}>Progress</th>
                    <th className="num">Found</th>
                    <th className="num">Missing</th>
                    <th className="num">Failed</th>
                    <th>Created</th>
                    <th>Updated</th>
                    <th className="acts">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((job) => (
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
                          {job.job_id.slice(0, 8)} · {number(job.total)}
                        </span>
                      </td>
                      <td>
                        <Stamp status={job.status} />
                      </td>
                      <td>
                        <div className="meter">
                          <div className="meter-bar" aria-hidden="true">
                            <div
                              className={`meter-fill ${
                                job.status === "paused"
                                  ? "paused"
                                  : job.status === "completed"
                                    ? "done"
                                    : ""
                              }`}
                              style={{ width: `${percent(job.processed, job.total)}%` }}
                            />
                          </div>
                          <div className="meter-line">
                            <b>{percent(job.processed, job.total)}%</b>
                            <span>
                              {number(job.processed)}/{number(job.total)}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td className="num ok">{number(job.successful)}</td>
                      <td className="num">{number(job.not_found)}</td>
                      <td className={`num ${job.failed ? "bad" : ""}`}>{number(job.failed)}</td>
                      <td className="mono" style={{ fontSize: 11, color: "var(--ink-3)" }}>
                        {formatDateTime(job.created_at)}
                      </td>
                      <td className="mono" style={{ fontSize: 11, color: "var(--ink-3)" }}>
                        {relativeTime(job.updated_at)}
                      </td>
                      <td className="acts">
                        <span className="row-acts">
                          <a
                            className="icon-btn"
                            href={endpoints.downloadUrl(job.job_id)}
                            download
                            title="Download results as JSON"
                            aria-label={`Download results for MC ${job.start_mc} to ${job.end_mc}`}
                            onClick={(event) => event.stopPropagation()}
                          >
                            <Download size={13} />
                          </a>
                          <ArrowRight size={13} className="muted" aria-hidden="true" />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Void
              title={jobs.length ? "No batches with this status" : "No batches yet"}
              action={
                jobs.length ? (
                  <button className="btn btn-sm" onClick={() => setStatus("all")}>
                    Show all
                  </button>
                ) : (
                  <button className="btn btn-sm btn-solid" onClick={onNewJob}>
                    Create the first batch
                  </button>
                )
              }
            >
              {jobs.length
                ? "Pick a different status above."
                : "Submit an MC range and its lookups will appear here."}
            </Void>
          )}
        </div>
      </section>
    </>
  );
}
