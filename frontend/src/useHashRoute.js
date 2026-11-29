import { useCallback, useEffect, useState } from "react";

/**
 * Minimal hash router.
 *
 * Routes:
 *   #/overview
 *   #/jobs
 *   #/jobs/<jobId>
 *   #/results?job=<jobId>
 *
 * Hash routing keeps the app a static bundle (no server rewrite rules) while
 * giving operators shareable links and working browser back/forward.
 */
function parse(hash) {
  const raw = (hash || "").replace(/^#/, "");
  const [path, search] = raw.split("?");
  const segments = path.split("/").filter(Boolean);
  const params = new URLSearchParams(search || "");

  if (!segments.length) return { page: "overview", jobId: "", resultsJobId: "" };

  const [root, id] = segments;
  if (root === "jobs" && id) return { page: "job", jobId: id, resultsJobId: "" };
  if (root === "jobs") return { page: "jobs", jobId: "", resultsJobId: "" };
  if (root === "results") {
    return { page: "results", jobId: "", resultsJobId: params.get("job") || "" };
  }
  return { page: "overview", jobId: "", resultsJobId: "" };
}

export function buildHash(page, { jobId, resultsJobId } = {}) {
  if (page === "job" && jobId) return `#/jobs/${jobId}`;
  if (page === "results" && resultsJobId) return `#/results?job=${encodeURIComponent(resultsJobId)}`;
  if (page === "jobs") return "#/jobs";
  if (page === "results") return "#/results";
  return "#/overview";
}

export function useHashRoute() {
  const [route, setRoute] = useState(() => parse(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((page, options = {}) => {
    const next = buildHash(page, options);
    if (window.location.hash !== next) {
      window.location.hash = next;
    } else {
      setRoute(parse(next));
    }
  }, []);

  return [route, navigate];
}
