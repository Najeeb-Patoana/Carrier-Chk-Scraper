import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Download,
  LayoutDashboard,
  ListOrdered,
  Plus,
  Search,
  Table2
} from "lucide-react";
import { number } from "../format.js";
import { Overlay } from "./ui.jsx";

/**
 * Command palette (Ctrl/⌘ + K).
 *
 * Actions and job navigation in one list. Matching is a simple subsequence
 * test so "j6" finds job 53c3…6a and "new" finds "New batch lookup".
 */
function fuzzy(needle, haystack) {
  const n = needle.toLowerCase();
  const h = haystack.toLowerCase();
  if (!n) return true;
  if (h.includes(n)) return true;
  let index = 0;
  for (const char of h) {
    if (char === n[index]) index += 1;
    if (index === n.length) return true;
  }
  return false;
}

export default function CommandPalette({ open, onClose, jobs, onNavigate, onNewJob, onOpenJob }) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
    }
  }, [open]);

  const items = useMemo(() => {
    const actions = [
      {
        id: "new-job",
        group: "Actions",
        label: "New batch lookup",
        sub: "Submit an MC range",
        icon: Plus,
        run: onNewJob
      },
      {
        id: "go-overview",
        group: "Actions",
        label: "Go to overview",
        sub: "Totals and active jobs",
        icon: LayoutDashboard,
        run: () => onNavigate("overview")
      },
      {
        id: "go-jobs",
        group: "Actions",
        label: "Go to jobs",
        sub: "All lookup batches",
        icon: ListOrdered,
        run: () => onNavigate("jobs")
      },
      {
        id: "go-results",
        group: "Actions",
        label: "Go to results",
        sub: "Browse carrier records",
        icon: Table2,
        run: () => onNavigate("results")
      }
    ];

    const jobItems = jobs.map((job) => ({
      id: `job-${job.job_id}`,
      group: "Jobs",
      label: `MC ${number(job.start_mc)}–${number(job.end_mc)}`,
      sub: `${job.job_id.slice(0, 12)} · ${job.status} · ${number(job.total)} numbers`,
      icon: ArrowRight,
      run: () => onOpenJob(job.job_id)
    }));

    const all = [...actions, ...jobItems];
    const filtered = query
      ? all.filter((item) => fuzzy(query, `${item.label} ${item.sub} ${item.id}`))
      : all;
    return filtered.slice(0, 40);
  }, [jobs, query, onNavigate, onNewJob, onOpenJob]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    const node = listRef.current?.querySelector('[aria-selected="true"]');
    node?.scrollIntoView({ block: "nearest" });
  }, [active]);

  function onKeyDown(event) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((current) => Math.min(current + 1, items.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((current) => Math.max(current - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const item = items[active];
      if (item) {
        onClose();
        item.run();
      }
    }
  }

  let lastGroup = null;

  return (
    <Overlay open={open} onClose={onClose} labelledBy="palette-label">
      <div className="palette" onKeyDown={onKeyDown}>
        <div className="palette-input">
          <Search size={16} aria-hidden="true" />
          <input
            id="palette-input"
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls="palette-list"
            aria-autocomplete="list"
            aria-labelledby="palette-label"
            placeholder="Search jobs or run a command"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
            spellCheck="false"
          />
          <span className="visually-hidden" id="palette-label">
            Command palette
          </span>
        </div>

        <div className="palette-list" id="palette-list" role="listbox" ref={listRef}>
          {items.length ? (
            items.map((item, index) => {
              const Icon = item.icon;
              const showGroup = item.group !== lastGroup;
              lastGroup = item.group;
              return (
                <div key={item.id}>
                  {showGroup ? <div className="palette-group">{item.group}</div> : null}
                  <button
                    type="button"
                    role="option"
                    aria-selected={index === active}
                    className="palette-item"
                    onMouseEnter={() => setActive(index)}
                    onClick={() => {
                      onClose();
                      item.run();
                    }}
                  >
                    <Icon size={14} aria-hidden="true" />
                    <span>
                      {item.label}
                      <span className="pi-sub">{item.sub}</span>
                    </span>
                    {index === active ? <span className="mono muted">↵</span> : null}
                  </button>
                </div>
              );
            })
          ) : (
            <div className="palette-empty">
              Nothing matches “{query}”. Try a job id, an MC range, or “new”.
            </div>
          )}
        </div>

        <div className="palette-foot">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> navigate
          </span>
          <span>
            <kbd>↵</kbd> open
          </span>
          <span>
            <kbd>esc</kbd> close
          </span>
          <span style={{ marginLeft: "auto" }}>
            <Download size={10} aria-hidden="true" /> job rows download in Jobs
          </span>
        </div>
      </div>
    </Overlay>
  );
}
