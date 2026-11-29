const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export const apiUrl = (path) => `${API_BASE}${path}`;

/** Error carrying the HTTP status so callers can branch on it. */
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * FastAPI returns validation errors as `detail: [{loc, msg, type}, ...]`.
 * Flatten that into a sentence a dispatcher can act on, rather than dumping
 * JSON into the UI.
 */
function describeDetail(detail, status) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (!item || typeof item !== "object") return null;
        const message = item.msg || item.message;
        if (!message) return null;
        const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : null;
        const cleaned = String(message).replace(/^Value error,\s*/i, "");
        return field ? `${field}: ${cleaned}` : cleaned;
      })
      .filter(Boolean);
    if (parts.length) return parts.join(". ");
  }
  if (detail && typeof detail === "object") {
    return detail.message || detail.msg || null;
  }
  return status ? `Request failed (HTTP ${status}).` : "Request failed.";
}

export async function api(path, options = {}) {
  const { signal, ...rest } = options;
  let response;
  try {
    response = await fetch(apiUrl(path), {
      ...rest,
      signal,
      headers: {
        Accept: "application/json",
        ...(rest.body ? { "Content-Type": "application/json" } : {}),
        ...rest.headers
      }
    });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    throw new ApiError(
      "Could not reach the lookup service. Check that the backend is running.",
      0
    );
  }

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message =
      describeDetail(data?.detail ?? data?.message, response.status) ||
      `Request failed (HTTP ${response.status}).`;
    throw new ApiError(message, response.status);
  }

  if (data === null && text) {
    throw new ApiError("The service returned an unexpected response format.", response.status);
  }
  return data ?? {};
}

export const endpoints = {
  health: () => api("/health"),
  stats: () => api("/api/stats"),
  jobs: (signal) => api("/api/jobs", { signal }),
  job: (jobId, signal) => api(`/api/jobs/${jobId}`, { signal }),
  jobResults: (jobId, params = {}, signal) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        query.set(key, String(value));
      }
    });
    const suffix = query.toString() ? `?${query}` : "";
    return api(`/api/jobs/${jobId}/results${suffix}`, { signal });
  },
  createJob: (payload) =>
    api("/api/jobs", { method: "POST", body: JSON.stringify(payload) }),
  resumeJob: (jobId) => api(`/api/jobs/${jobId}/resume`, { method: "POST" }),
  cancelJob: (jobId) => api(`/api/jobs/${jobId}/cancel`, { method: "POST" }),
  lookup: (mcNumber) =>
    api("/api/lookup", { method: "POST", body: JSON.stringify({ mc_number: mcNumber }) }),
  downloadUrl: (jobId) => apiUrl(`/api/jobs/${jobId}/download`)
};
