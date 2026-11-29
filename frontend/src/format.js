export const STATUS_LABELS = {
  queued: "Queued",
  running: "Running",
  paused: "Paused",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  cancelling: "Cancelling"
};

export const TERMINAL_JOB_STATUSES = new Set(["completed", "failed", "cancelled"]);
export const ACTIVE_JOB_STATUSES = new Set(["queued", "running"]);

export const LOOKUP_STATUS_LABELS = {
  success: "Successful",
  not_found: "Not found",
  error: "Failed",
  rate_limited: "Rate limited"
};

export const number = (value) => Number(value || 0).toLocaleString();

export function percent(processed, total) {
  const done = Number(processed) || 0;
  const all = Number(total) || 0;
  if (all <= 0) return 0;
  return Math.min(100, Math.max(0, Math.floor((done / all) * 100)));
}

export function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  });
}

/** Short clock time, for dense table cells. */
export function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit"
  });
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${Math.round(seconds % 60)}s`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
}

export function elapsedSeconds(startIso, endIso) {
  if (!startIso) return null;
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return null;
  return (end - start) / 1000;
}

export function humanize(value) {
  if (value === null || value === undefined || value === "") return "—";
  return String(value).replaceAll("_", " ");
}

/** Inclusive count of an MC range, or 0 when the range is not usable. */
export function rangeSize(start, end) {
  const from = Number(start);
  const to = Number(end);
  if (!Number.isFinite(from) || !Number.isFinite(to)) return 0;
  if (from < 1 || to < 1 || to < from) return 0;
  return to - from + 1;
}

/**
 * Remaining time for a running job.
 *
 * Uses the observed average time per record when the job has produced enough
 * samples, otherwise falls back to the configured delay. Returns null rather
 * than guessing when there is nothing to base it on.
 */
export function estimateRemaining(job) {
  if (!job || job.status !== "running") return null;
  const remaining = Number(job.total || 0) - Number(job.processed || 0);
  if (remaining <= 0) return null;

  const elapsed = elapsedSeconds(job.started_at, null);
  const processed = Number(job.processed || 0);
  if (elapsed !== null && processed >= 5) {
    const perRecord = elapsed / processed;
    if (perRecord > 0) return remaining * perRecord;
  }

  const delay = Number(job.request_delay_seconds);
  if (Number.isFinite(delay) && delay > 0) return remaining * delay;
  return null;
}

/** Minimum wall time a batch will take, before responses and retries. */
export function estimateBatchDuration(total, delaySeconds) {
  const seconds = Number(total) * Math.max(0, Number(delaySeconds) || 0);
  if (!Number.isFinite(seconds) || seconds <= 0) return null;
  return seconds;
}

export function relativeTime(value) {
  if (!value) return "—";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return "—";
  const diff = Math.round((Date.now() - then) / 1000);
  if (diff < 10) return "just now";
  if (diff < 60) return `${diff}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}
