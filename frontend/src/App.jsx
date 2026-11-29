import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowLeft, ArrowUpRight,
  BriefcaseBusiness, Check, CheckCircle2, ChevronDown, Clock3, Database,
  FileJson, Filter, Gauge, LayoutDashboard, LoaderCircle, Plus, RefreshCw,
  Search, ShieldCheck, Truck, X
} from "lucide-react";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const apiUrl = (path) => `${API_BASE}${path}`;

async function api(path, options = {}) {
  const response = await fetch(apiUrl(path), {
    ...options,
    headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers }
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = data.detail || data.message || `Request failed (${response.status})`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return data;
}

const fmtDate = (value) => value ? new Date(value).toLocaleString() : "—";
const number = (value) => Number(value || 0).toLocaleString();
const pct = (processed, total) => total ? Math.min(100, Math.round((processed / total) * 100)) : 0;

function StatusPill({ status }) {
  const value = (status || "unknown").toLowerCase();
  const labels = { completed: "Completed", running: "Running", queued: "Queued", failed: "Failed", cancelled: "Cancelled" };
  return <span className={`pill status-${value}`}><i />{labels[value] || value}</span>;
}

function Metric({ icon: Icon, label, value, detail, tone = "" }) {
  return <div className="metric-card">
    <div className={`metric-icon ${tone}`}><Icon size={18} /></div>
    <div className="metric-copy"><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</div>
  </div>;
}

function ProgressBar({ processed, total }) {
  const value = pct(processed, total);
  return <div className="progress-wrap">
    <div className="progress-track"><div className="progress-fill" style={{ width: `${value}%` }} /></div>
    <div className="progress-meta"><strong>{value}%</strong><span>{number(processed)} of {number(total)} MC numbers processed</span></div>
  </div>;
}

function NewJobModal({ onClose, onCreated }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [delay, setDelay] = useState("1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const total = start && end && Number(end) >= Number(start) ? Number(end) - Number(start) + 1 : 0;

  async function submit(event) {
    event.preventDefault();
    setError("");
    if (!start || !end || !Number.isInteger(Number(start)) || !Number.isInteger(Number(end)) || Number(start) < 1 || Number(end) < 1) {
      setError("Enter a valid numeric MC range.");
      return;
    }
    if (Number(end) < Number(start)) {
      setError("End MC must be greater than or equal to Start MC.");
      return;
    }
    if (total > 5000) {
      setError("A single job can contain up to 5,000 MC numbers.");
      return;
    }
    setBusy(true);
    try {
      const job = await api("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          start_mc: Number(start),
          end_mc: Number(end),
          request_delay_seconds: Number(delay)
        })
      });
      onCreated(job);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
    <section className="modal">
      <div className="modal-head"><div><span className="eyebrow">NEW LOOKUP</span><h2>Create batch job</h2><p>Submit an inclusive MC range to the lookup pipeline.</p></div><button className="icon-btn" onClick={onClose}><X size={19}/></button></div>
      <form onSubmit={submit}>
        <div className="form-grid">
          <label>Start MC number<input inputMode="numeric" value={start} onChange={e => setStart(e.target.value.replace(/\D/g, ""))} placeholder="658900" required /></label>
          <label>End MC number<input inputMode="numeric" value={end} onChange={e => setEnd(e.target.value.replace(/\D/g, ""))} placeholder="663899" required /></label>
        </div>
        <label className="field-label">Delay between requests
          <div className="input-with-suffix"><input type="number" min="0.5" max="60" step="0.5" value={delay} onChange={e => setDelay(e.target.value)} required/><span>seconds</span></div>
        </label>
        <div className="range-preview"><div><span>MC numbers in this job</span><strong>{number(total)}</strong></div><span className={total > 5000 ? "text-danger" : "muted"}>Maximum 5,000 per job</span></div>
        <div className="notice"><Clock3 size={16}/><span>At a 1-second delay, 5,000 lookups take at least 83 minutes, plus response and retry time. Keep the delay within the source service's permitted limits.</span></div>
        {error && <div className="form-error"><AlertCircle size={16}/>{error}</div>}
        <div className="modal-actions"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !total || total > 5000}>{busy ? <LoaderCircle className="spin" size={16}/> : <Plus size={16}/>}Create job</button></div>
      </form>
    </section>
  </div>;
}

function CarrierDetail({ record, onClose }) {
  if (!record) return null;
  const company = record.company || {};
  const classification = record.business_classification || {};
  const authority = record.authority || {};
  const insurance = record.insurance || {};
  const fleet = record.fleet || {};
  const address = record.address?.physical;
  const contact = record.contact || {};
  const addressText = address ? [address.street, address.city, address.state, address.zip].filter(Boolean).join(", ") : "—";
  return <div className="drawer-backdrop" onMouseDown={e => e.target === e.currentTarget && onClose()}>
    <aside className="detail-drawer">
      <div className="drawer-head"><div><span className="eyebrow">CARRIER RECORD</span><h2>MC {record.mc_number}</h2></div><button className="icon-btn" onClick={onClose}><X size={19}/></button></div>
      <div className="drawer-company"><h3>{company.legal_name || "Company name unavailable"}</h3><p>{company.dba_name || "No DBA listed"}</p><span className="role-tag">{classification.display_label || "Unclassified"}</span></div>
      <div className="detail-section"><h4>Company overview</h4><div className="detail-grid">
        <Detail label="USDOT" value={record.dot_number}/><Detail label="Registration" value={company.registration_status}/><Detail label="Organization" value={company.business_organization}/><Detail label="Physical address" value={addressText}/><Detail label="Phone" value={contact.phone}/><Detail label="Email" value={contact.email}/><Detail label="Website" value={contact.website}/>
      </div></div>
      <div className="detail-section"><h4>Operating authority</h4><div className="authority-grid">
        <Authority label="Common carrier" value={authority.common}/><Authority label="Contract carrier" value={authority.contract}/><Authority label="Broker" value={authority.broker}/>
      </div><p className="subtle-note">Current active authority is distinct from historical role evidence. Verify critical authority status with FMCSA before dispatch.</p></div>
      <div className="detail-section"><h4>Fleet snapshot</h4><div className="fleet-grid"><Detail label="Drivers" value={fleet.drivers}/><Detail label="CDL drivers" value={fleet.cdl_drivers}/><Detail label="Power units" value={fleet.power_units}/><Detail label="Tractors owned / leased" value={`${fleet.tractors?.owned ?? "—"} / ${fleet.tractors?.leased ?? "—"}`}/></div></div>
      <div className="detail-section"><h4>Insurance filings</h4><p>{insurance.display_label || "Insurance status unknown"}</p><p className="subtle-note">{insurance.verification_note || "Review insurer, coverage type, effective and cancellation dates, and required limits."}</p><div className="detail-grid"><Detail label="Returned filings" value={insurance.filings?.length ?? 0}/><Detail label="Pending filings" value={insurance.pending_filings?.length ?? 0}/><Detail label="BIPD indicator" value={insurance.indicators?.bipd_file}/><Detail label="Cargo indicator" value={insurance.indicators?.cargo_file}/></div></div>
      {record.cargo?.length > 0 && <div className="detail-section"><h4>Cargo carried</h4><div className="tag-list">{record.cargo.map(item => <span key={item}>{item}</span>)}</div></div>}
      <div className="drawer-footer"><span>Source: {record.source || "CarrierCHK"}</span><span>MC {record.mc_number}</span></div>
    </aside>
  </div>;
}

function Detail({ label, value }) {
  return <div className="detail-item"><span>{label}</span><strong>{value === null || value === undefined || value === "" ? "—" : String(value)}</strong></div>;
}
function Authority({ label, value }) {
  const v = (value || "unknown").toLowerCase();
  return <div className="authority-item"><span>{label}</span><b className={`authority-${v}`}>{(value || "unknown").replaceAll("_", " ")}</b></div>;
}

function App() {
  const [page, setPage] = useState("overview");
  const [jobs, setJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [selectedJob, setSelectedJob] = useState(null);
  const [results, setResults] = useState([]);
  const [health, setHealth] = useState("checking");
  const [loadingJobs, setLoadingJobs] = useState(true);
  const [loadingResults, setLoadingResults] = useState(false);
  const [error, setError] = useState("");
  const [showNewJob, setShowNewJob] = useState(false);
  const [detailRecord, setDetailRecord] = useState(null);
  const [query, setQuery] = useState("");
  const [resultFilter, setResultFilter] = useState("all");
  const [singleMc, setSingleMc] = useState("");
  const [singleResult, setSingleResult] = useState(null);
  const [singleBusy, setSingleBusy] = useState(false);

  const loadJobs = useCallback(async () => {
    try {
      const data = await api("/api/jobs");
      const items = data.jobs || [];
      setJobs(items);
      setError("");
      setSelectedJobId(current => current || items[0]?.job_id || "");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingJobs(false);
    }
  }, []);

  const loadHealth = useCallback(async () => {
    try { await api("/health"); setHealth("online"); }
    catch { setHealth("offline"); }
  }, []);

  const loadSelected = useCallback(async (jobId, includeResults = true) => {
    if (!jobId) { setSelectedJob(null); setResults([]); return; }
    try {
      const job = await api(`/api/jobs/${jobId}`);
      setSelectedJob(job);
      if (includeResults) {
        setLoadingResults(true);
        const payload = await api(`/api/jobs/${jobId}/results`);
        setResults(payload.results || []);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingResults(false);
    }
  }, []);

  useEffect(() => { loadJobs(); loadHealth(); }, [loadJobs, loadHealth]);
  useEffect(() => {
    if (!selectedJobId) return;
    loadSelected(selectedJobId, true);
  }, [selectedJobId, loadSelected]);
  useEffect(() => {
    const timer = setInterval(() => { loadJobs(); loadHealth(); if (selectedJobId) loadSelected(selectedJobId, true); }, 5000);
    return () => clearInterval(timer);
  }, [loadJobs, loadHealth, loadSelected, selectedJobId]);

  const stats = useMemo(() => ({
    total: jobs.length,
    running: jobs.filter(j => ["running", "queued"].includes(j.status)).length,
    completed: jobs.filter(j => j.status === "completed").length,
    processed: jobs.reduce((sum, j) => sum + Number(j.processed || 0), 0)
  }), [jobs]);

  const filteredResults = useMemo(() => {
    const q = query.trim().toLowerCase();
    return results.filter(record => {
      const name = record.company?.legal_name || "";
      const classification = record.business_classification?.display_label || "";
      const matchesText = !q || [record.mc_number, record.dot_number, name, classification].some(v => String(v || "").toLowerCase().includes(q));
      const status = record.lookup_status || "unknown";
      const matchesFilter = resultFilter === "all" || status === resultFilter;
      return matchesText && matchesFilter;
    });
  }, [results, query, resultFilter]);

  async function handleCreated(job) {
    await loadJobs();
    setSelectedJobId(job.job_id);
    setPage("jobs");
  }

  async function runSingle(event) {
    event.preventDefault();
    if (!singleMc.trim()) return;
    setSingleBusy(true); setSingleResult(null); setError("");
    try {
      const data = await api("/api/lookup", { method: "POST", body: JSON.stringify({ mc_number: singleMc.trim() }) });
      setSingleResult(data);
    } catch (err) { setError(err.message); }
    finally { setSingleBusy(false); }
  }

  async function downloadResults() {
    if (!selectedJobId) return;
    try {
      const response = await fetch(apiUrl(`/api/jobs/${selectedJobId}/download`));
      if (!response.ok) throw new Error("Could not download results.");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `carrier-results-${selectedJob?.start_mc || "job"}-${selectedJob?.end_mc || ""}.json`;
      document.body.appendChild(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url);
    } catch (err) { setError(err.message); }
  }

  const activeJob = selectedJob || jobs.find(j => j.job_id === selectedJobId);
  const isActive = activeJob && ["running", "queued"].includes(activeJob.status);

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><Truck size={21}/></div><div><strong>Carrier<span>Lookup</span></strong><small>OPERATIONS CONSOLE</small></div></div>
      <div className="workspace-label">WORKSPACE</div>
      <nav>
        <button className={page === "overview" ? "nav-item active" : "nav-item"} onClick={() => setPage("overview")}><LayoutDashboard size={18}/>Overview</button>
        <button className={page === "jobs" ? "nav-item active" : "nav-item"} onClick={() => setPage("jobs")}><Activity size={18}/>Jobs <span className="nav-count">{stats.total}</span></button>
        <button className={page === "results" ? "nav-item active" : "nav-item"} onClick={() => setPage("results")}><Database size={18}/>Results</button>
      </nav>
      <div className="sidebar-bottom"><div className={`connection-dot ${health}`}/><div><strong>API {health === "online" ? "Connected" : health === "offline" ? "Offline" : "Checking"}</strong><small>FastAPI · localhost:8000</small></div><button className="icon-btn refresh-side" onClick={() => {loadHealth();loadJobs();}} title="Refresh"><RefreshCw size={15}/></button></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><div><span className="breadcrumb">Carrier Lookup <b>/</b> {page === "overview" ? "Overview" : page === "jobs" ? "Jobs" : "Results"}</span><h1>{page === "overview" ? "Operations overview" : page === "jobs" ? "Lookup jobs" : "Lookup results"}</h1></div><div className="top-actions"><span className="live-indicator"><i/>Live updates</span><button className="btn btn-primary" onClick={() => setShowNewJob(true)}><Plus size={16}/>New batch job</button></div></header>
      {error && <div className="global-error"><AlertCircle size={16}/>{error}<button onClick={() => setError("")}><X size={15}/></button></div>}

      {page === "overview" && <>
        <section className="welcome-row"><div><h2>Pipeline at a glance</h2><p>Monitor MC lookups, track batch execution, and review normalized carrier records.</p></div><span className="updated-label"><RefreshCw size={13}/> Auto-refresh every 5 seconds</span></section>
        <section className="metrics-grid">
          <Metric icon={BriefcaseBusiness} label="Total jobs" value={number(stats.total)} detail="All submitted batches" />
          <Metric icon={Activity} label="Active jobs" value={number(stats.running)} detail="Queued or processing" tone="blue"/>
          <Metric icon={CheckCircle2} label="Completed jobs" value={number(stats.completed)} detail="Finished batches" tone="green"/>
          <Metric icon={Gauge} label="MCs processed" value={number(stats.processed)} detail="Across all jobs" tone="violet"/>
        </section>
        <div className="content-grid">
          <section className="panel recent-panel">
            <div className="panel-heading"><div><h3>Recent jobs</h3><p>Your latest lookup batches</p></div><button className="text-btn" onClick={() => setPage("jobs")}>View all <ArrowUpRight size={14}/></button></div>
            <JobsTable jobs={jobs.slice(0, 6)} onSelect={id => {setSelectedJobId(id);setPage("jobs");}} selectedJobId={selectedJobId}/>
            {!jobs.length && <EmptyState title="No jobs yet" text="Create your first MC range lookup to see pipeline activity here."/>}
          </section>
          <section className="panel quick-panel">
            <div className="panel-heading"><div><h3>Quick lookup</h3><p>Check one MC number instantly</p></div><div className="quick-icon"><Search size={17}/></div></div>
            <form className="quick-form" onSubmit={runSingle}><label>MC number</label><div className="quick-input"><span>MC</span><input value={singleMc} onChange={e => setSingleMc(e.target.value.replace(/\D/g, ""))} placeholder="Enter number" required/><button className="btn btn-primary" disabled={singleBusy || !singleMc}>{singleBusy ? <LoaderCircle className="spin" size={15}/> : <ArrowUpRight size={15}/>}</button></div></form>
            {singleResult && <div className="quick-result"><div><CheckCircle2 size={16}/><strong>{singleResult.company?.legal_name || `MC ${singleResult.mc_number}`}</strong></div><span>{singleResult.business_classification?.display_label || singleResult.lookup_status}</span><button className="text-btn" onClick={() => setDetailRecord(singleResult)}>View record <ArrowUpRight size={13}/></button></div>}
            <div className="quick-footnote"><ShieldCheck size={15}/>Single lookup uses the same FastAPI service and normalizer.</div>
          </section>
        </div>
        {activeJob && <section className="panel active-job-panel"><div className="panel-heading"><div><h3>Selected job progress</h3><p>MC {activeJob.start_mc} – {activeJob.end_mc}</p></div><StatusPill status={activeJob.status}/></div><ProgressBar processed={activeJob.processed} total={activeJob.total}/><div className="job-breakdown"><span><b className="dot success"/>Successful <strong>{number(activeJob.successful)}</strong></span><span><b className="dot neutral"/>Not found <strong>{number(activeJob.not_found)}</strong></span><span><b className="dot danger"/>Failed <strong>{number(activeJob.failed)}</strong></span><button className="text-btn" onClick={() => setPage("jobs")}>Open job details <ArrowUpRight size={13}/></button></div></section>}
      </>}

      {page === "jobs" && <section className="panel page-panel">
        <div className="panel-heading"><div><h3>All lookup jobs</h3><p>Track every submitted MC range and its processing status.</p></div><button className="btn btn-secondary" onClick={() => {loadJobs(); if(selectedJobId)loadSelected(selectedJobId,true);}}><RefreshCw size={15}/>Refresh</button></div>
        <JobsTable jobs={jobs} onSelect={id => setSelectedJobId(id)} selectedJobId={selectedJobId}/>
        {loadingJobs && <div className="loading-line"><LoaderCircle className="spin" size={16}/>Loading jobs…</div>}
        {!loadingJobs && !jobs.length && <EmptyState title="No lookup jobs" text="Create a batch job to begin processing MC numbers." action={<button className="btn btn-primary" onClick={() => setShowNewJob(true)}><Plus size={15}/>Create job</button>}/>}
        {activeJob && <div className="selected-job">
          <div className="selected-job-head"><div><span className="eyebrow">JOB DETAILS</span><h3>MC {number(activeJob.start_mc)} – {number(activeJob.end_mc)}</h3><p className="job-id">ID: {activeJob.job_id}</p></div><div className="selected-actions"><StatusPill status={activeJob.status}/><button className="btn btn-secondary" onClick={downloadResults}><ArrowDownToLine size={15}/>Download JSON</button></div></div>
          <ProgressBar processed={activeJob.processed} total={activeJob.total}/>
          <div className="job-stats"><div><span>Successful</span><strong className="green-text">{number(activeJob.successful)}</strong></div><div><span>Not found</span><strong>{number(activeJob.not_found)}</strong></div><div><span>Failed</span><strong className="red-text">{number(activeJob.failed)}</strong></div><div><span>Request delay</span><strong>{activeJob.request_delay_seconds ?? "—"}s</strong></div><div><span>Created</span><strong>{fmtDate(activeJob.created_at)}</strong></div><div><span>Finished</span><strong>{fmtDate(activeJob.finished_at)}</strong></div></div>
          {activeJob.error && <div className="form-error"><AlertCircle size={15}/>{activeJob.error}</div>}
          <div className="panel-subheading"><div><h4>Latest available results</h4><p>{number(results.length)} records currently available in aggregate results file</p></div><button className="text-btn" onClick={() => setPage("results")}>Open results <ArrowUpRight size={13}/></button></div>
          <ResultsTable records={results.slice(0, 8)} onOpen={setDetailRecord}/>
          {isActive && <div className="running-note"><LoaderCircle className="spin" size={15}/>This job is processing. Progress and results refresh automatically. Keep the FastAPI process running until completion.</div>}
        </div>}
      </section>}

      {page === "results" && <section className="panel page-panel">
        <div className="panel-heading results-heading"><div><h3>Carrier records</h3><p>Search and inspect normalized records returned by the selected job.</p></div><div className="results-actions"><select value={selectedJobId} onChange={e => setSelectedJobId(e.target.value)}><option value="">Select a job</option>{jobs.map(j => <option key={j.job_id} value={j.job_id}>MC {j.start_mc}–{j.end_mc} · {j.status}</option>)}</select><button className="btn btn-secondary" onClick={downloadResults} disabled={!selectedJobId}><ArrowDownToLine size={15}/>Export JSON</button></div></div>
        {activeJob && <div className="results-context"><div><span>Selected batch</span><strong>MC {number(activeJob.start_mc)} – {number(activeJob.end_mc)}</strong></div><div><span>Available records</span><strong>{number(results.length)}</strong></div><div><span>Job status</span><StatusPill status={activeJob.status}/></div><ProgressBar processed={activeJob.processed} total={activeJob.total}/></div>}
        <div className="table-toolbar"><div className="search-box"><Search size={16}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search MC, USDOT, company…"/></div><div className="filter-control"><Filter size={15}/><select value={resultFilter} onChange={e => setResultFilter(e.target.value)}><option value="all">All statuses</option><option value="success">Successful</option><option value="not_found">Not found</option><option value="error">Failed</option></select><span>{filteredResults.length} shown</span></div></div>
        <ResultsTable records={filteredResults} onOpen={setDetailRecord} loading={loadingResults}/>
        {!results.length && !loadingResults && <EmptyState title={selectedJobId ? "No results available yet" : "Choose a job"} text={selectedJobId ? "The aggregate results file is updated periodically while a job is running." : "Select a lookup job above to view its carrier records."}/>}
        {activeJob && <div className="results-footnote"><ShieldCheck size={15}/>Carrier role and authority labels are normalized from source data. Verify operating authority and insurance with FMCSA before dispatch.</div>}
      </section>}
      <footer className="app-footer"><span>Carrier Lookup Operations Console</span><span>Separate React frontend · FastAPI backend</span></footer>
    </main>
    {showNewJob && <NewJobModal onClose={() => setShowNewJob(false)} onCreated={handleCreated}/>}
    <CarrierDetail record={detailRecord} onClose={() => setDetailRecord(null)}/>
  </div>;
}

function JobsTable({ jobs, onSelect, selectedJobId }) {
  if (!jobs.length) return null;
  return <div className="table-scroll"><table><thead><tr><th>MC RANGE</th><th>PROGRESS</th><th>RESULTS</th><th>STATUS</th><th>CREATED</th><th/></tr></thead><tbody>
    {jobs.map(job => <tr key={job.job_id} className={selectedJobId === job.job_id ? "row-selected" : ""} onClick={() => onSelect(job.job_id)}>
      <td><strong className="range-cell">{number(job.start_mc)} – {number(job.end_mc)}</strong><small>{job.job_id.slice(0, 12)}…</small></td>
      <td className="progress-cell"><div className="mini-progress"><i style={{width: `${pct(job.processed, job.total)}%`}}/></div><small>{number(job.processed)} / {number(job.total)} · {pct(job.processed, job.total)}%</small></td>
      <td><div className="result-counts"><b className="green-text">{number(job.successful)}</b><b>{number(job.not_found)}</b><b className="red-text">{number(job.failed)}</b></div></td>
      <td><StatusPill status={job.status}/></td><td className="date-cell">{fmtDate(job.created_at)}</td><td><ChevronDown className="row-chevron" size={16}/></td>
    </tr>)}
  </tbody></table></div>;
}

function ResultsTable({ records, onOpen, loading = false }) {
  if (loading && !records.length) return <div className="loading-line"><LoaderCircle className="spin" size={16}/>Loading carrier records…</div>;
  if (!records.length) return null;
  return <div className="table-scroll"><table className="results-table"><thead><tr><th>MC / USDOT</th><th>COMPANY</th><th>BUSINESS ROLE</th><th>REGISTRATION</th><th>AUTHORITY</th><th>INSURANCE</th><th/></tr></thead><tbody>
    {records.map((record, index) => {
      const classification = record.business_classification || {};
      const company = record.company || {};
      const authority = record.authority || {};
      const insurance = record.insurance || {};
      return <tr key={`${record.mc_number}-${index}`} onClick={() => onOpen(record)}>
        <td><strong>MC {record.mc_number || "—"}</strong><small>USDOT {record.dot_number || "—"}</small></td>
        <td className="company-cell"><strong>{company.legal_name || (record.lookup_status === "not_found" ? "No record found" : "Company unavailable")}</strong><small>{company.dba_name || "—"}</small></td>
        <td>{record.lookup_status === "success" ? <span className={`role-tag role-${classification.display_category || "unknown"}`}>{classification.display_label || "Unclassified"}</span> : <span className="muted">{record.lookup_status === "error" ? "Lookup error" : "Not found"}</span>}</td>
        <td><span className={`plain-status ${company.registration_status || "unknown"}`}>{company.registration_status || "—"}</span></td>
        <td><div className="authority-stack"><span>Carrier: {authority.common || "—"} / {authority.contract || "—"}</span><span>Broker: {authority.broker || "—"}</span></div></td>
        <td><span className="insurance-label">{insurance.display_label || "—"}</span></td>
        <td><ArrowUpRight size={15} className="open-record"/></td>
      </tr>;
    })}
  </tbody></table></div>;
}

function EmptyState({ title, text, action }) {
  return <div className="empty-state"><div className="empty-icon"><FileJson size={22}/></div><strong>{title}</strong><p>{text}</p>{action}</div>;
}

export default App;
