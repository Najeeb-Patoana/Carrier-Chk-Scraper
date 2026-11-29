import { useEffect, useId, useRef, useState } from "react";
import { AlertCircle, Check, Copy, LoaderCircle, X } from "lucide-react";
import { STATUS_LABELS, percent, number } from "../format.js";

/** Job status stamp. Colour is the only place semantic colour appears. */
export function Stamp({ status }) {
  const value = (status || "unknown").toLowerCase();
  return <span className={`stamp stamp-${value}`}>{STATUS_LABELS[value] || value}</span>;
}

/** Thin measured rule with mono figures underneath. */
export function Meter({ processed, total, status, showLabel = true }) {
  const value = percent(processed, total);
  const tone = status === "paused" ? "paused" : status === "completed" ? "done" : "";
  return (
    <div className="meter">
      <div
        className="meter-bar"
        role="progressbar"
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`${value} percent complete`}
      >
        <div className={`meter-fill ${tone}`} style={{ width: `${value}%` }} />
      </div>
      {showLabel ? (
        <div className="meter-line">
          <b>{value}%</b>
          <span>
            {number(processed)}/{number(total)}
          </span>
        </div>
      ) : null}
    </div>
  );
}

export function Figure({ label, value, note, tone }) {
  return (
    <dl className={`figure ${tone || ""}`}>
      <dt>{label}</dt>
      <dd>{value}</dd>
      {note ? <span className="figure-note">{note}</span> : null}
    </dl>
  );
}

export function Notice({ tone = "info", title, children, onDismiss }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === "bad" ? "alert" : "status"}>
      <AlertCircle size={14} aria-hidden="true" />
      <div className="notice-body">
        {title ? <strong>{title}</strong> : null}
        {children ? <p>{children}</p> : null}
      </div>
      {onDismiss ? (
        <button className="notice-close" onClick={onDismiss} aria-label="Dismiss">
          <X size={13} />
        </button>
      ) : null}
    </div>
  );
}

export function Void({ title, children, action }) {
  return (
    <div className="void">
      <strong>{title}</strong>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  );
}

export function SkeletonRows({ rows = 5, columns = 5 }) {
  return (
    <div aria-hidden="true">
      {Array.from({ length: rows }, (_, r) => (
        <div className="skel-row" key={r}>
          {Array.from({ length: columns }, (_, c) => (
            <span className="skel" key={c} style={{ width: `${100 / columns}%` }} />
          ))}
        </div>
      ))}
    </div>
  );
}

export function Busy({ label = "Loading" }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center" }}>
      <LoaderCircle className="spin" size={14} aria-hidden="true" />
      <span className="visually-hidden">{label}</span>
    </span>
  );
}

/**
 * Copy-to-clipboard affordance for job ids and MC numbers.
 * Shows a tick for a moment so the action is confirmed where it happened.
 */
export function Copyable({ value, label, className = "" }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null);

  useEffect(() => () => clearTimeout(timer.current), []);

  async function copy(event) {
    event.stopPropagation();
    event.preventDefault();
    try {
      await navigator.clipboard.writeText(String(value));
    } catch {
      // Clipboard can be unavailable (insecure origin, denied permission).
      return;
    }
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 1400);
  }

  return (
    <button
      type="button"
      className={`copy ${className}`}
      onClick={copy}
      title={`Copy ${label || "value"}`}
      aria-label={`Copy ${label || "value"} ${value}`}
    >
      {copied ? <Check size={11} /> : <Copy size={11} />}
      {copied ? "copied" : value}
    </button>
  );
}

/**
 * Accessible overlay: Escape closes, scroll locks, focus is trapped and
 * restored to the trigger.
 */
export function Overlay({ open, onClose, children, align = "center", labelledBy, initialFocus }) {
  const ref = useRef(null);
  const restoreTo = useRef(null);

  // Keep the latest callbacks in refs. Without this, a parent that passes an
  // inline function (the normal case) gives onClose a new identity on every
  // render, which re-ran the effect on each keystroke and stole focus back to
  // the first field — the operator could not click into any other input.
  const onCloseRef = useRef(onClose);
  const initialFocusRef = useRef(initialFocus);
  useEffect(() => {
    onCloseRef.current = onClose;
    initialFocusRef.current = initialFocus;
  });

  useEffect(() => {
    if (!open) return undefined;
    restoreTo.current = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const node = ref.current;
    const target =
      (initialFocusRef.current && node?.querySelector(initialFocusRef.current)) ||
      node?.querySelector(
        'input, button, [href], select, textarea, [tabindex]:not([tabindex="-1"])'
      );
    target?.focus?.();

    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab" || !node) return;
      const items = Array.from(
        node.querySelectorAll(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((item) => item.offsetParent !== null);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      restoreTo.current?.focus?.();
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className={`scrim ${align === "right" ? "scrim-right" : "scrim-center"}`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={labelledBy}>
        {children}
      </div>
    </div>
  );
}

export function useHeadingId() {
  return useId();
}
