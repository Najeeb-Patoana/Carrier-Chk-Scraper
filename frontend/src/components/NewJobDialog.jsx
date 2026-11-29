import { useMemo, useState } from "react";
import { Plus, X } from "lucide-react";
import { endpoints } from "../api.js";
import {
  estimateBatchDuration,
  formatDuration,
  number,
  rangeSize
} from "../format.js";
import { Busy, Notice, Overlay, useHeadingId } from "./ui.jsx";

const MAX_JOB_SIZE = 5000;
const MIN_DELAY = 0.5;
const MAX_DELAY = 3600;

function validate({ start, end, delay, total }) {
  const errors = {};
  if (!start) errors.start = "Enter a starting MC number.";
  else if (!Number.isInteger(Number(start)) || Number(start) < 1)
    errors.start = "Use a whole number above 0.";

  if (!end) errors.end = "Enter an ending MC number.";
  else if (!Number.isInteger(Number(end)) || Number(end) < 1)
    errors.end = "Use a whole number above 0.";
  else if (start && Number(end) < Number(start))
    errors.end = "End must be at or above the start.";

  if (!errors.start && !errors.end && total > MAX_JOB_SIZE)
    errors.end = `That range is ${number(total)} numbers; the limit is ${number(MAX_JOB_SIZE)}.`;

  const delayValue = Number(delay);
  if (!Number.isFinite(delayValue) || delayValue < MIN_DELAY || delayValue > MAX_DELAY)
    errors.delay = `Between ${MIN_DELAY} and ${number(MAX_DELAY)} seconds.`;

  return errors;
}

export default function NewJobDialog({ open, onClose, onCreated }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [delay, setDelay] = useState("3");
  const [touched, setTouched] = useState({});
  const [busy, setBusy] = useState(false);
  const [serverError, setServerError] = useState("");
  const headingId = useHeadingId();

  const total = rangeSize(start, end);
  const errors = useMemo(() => validate({ start, end, delay, total }), [start, end, delay, total]);
  const hasErrors = Object.keys(errors).length > 0;
  const showError = (field) => (touched[field] ? errors[field] : undefined);

  const overLimit = total > MAX_JOB_SIZE;
  const duration = estimateBatchDuration(total, delay);
  const fill = Math.min(100, (total / MAX_JOB_SIZE) * 100);

  function reset() {
    setStart("");
    setEnd("");
    setDelay("3");
    setTouched({});
    setServerError("");
  }

  function close() {
    if (busy) return;
    reset();
    onClose();
  }

  function touch(field, value, setter) {
    setter(value);
    setTouched((prev) => ({ ...prev, [field]: true }));
  }

  async function submit(event) {
    event.preventDefault();
    setTouched({ start: true, end: true, delay: true });
    if (hasErrors) return;
    setBusy(true);
    setServerError("");
    try {
      const job = await endpoints.createJob({
        start_mc: Number(start),
        end_mc: Number(end),
        request_delay_seconds: Number(delay)
      });
      reset();
      onCreated(job);
    } catch (error) {
      // Keep what was typed so a retry does not mean retyping.
      setServerError(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Overlay open={open} onClose={close} labelledBy={headingId} initialFocus="#start-mc">
      <div className="dialog">
        <div className="dialog-head">
          <div>
            <h2 id={headingId}>New batch lookup</h2>
            <p>Looks up every MC number from start to end, inclusive.</p>
          </div>
          <button className="icon-btn" onClick={close} aria-label="Close" disabled={busy}>
            <X size={16} />
          </button>
        </div>

        <form onSubmit={submit} noValidate>
          <div className="dialog-body">
            <div className="form-pair">
              <div className="field">
                <label htmlFor="start-mc">Starting MC</label>
                <input
                  id="start-mc"
                  className="mono"
                  inputMode="numeric"
                  autoComplete="off"
                  value={start}
                  aria-invalid={Boolean(showError("start"))}
                  onChange={(event) => touch("start", event.target.value.replace(/\D/g, ""), setStart)}
                  onBlur={() => setTouched((prev) => ({ ...prev, start: true }))}
                  placeholder="658900"
                />
                {showError("start") ? <span className="err-text">{showError("start")}</span> : null}
              </div>

              <div className="field">
                <label htmlFor="end-mc">Ending MC</label>
                <input
                  id="end-mc"
                  className="mono"
                  inputMode="numeric"
                  autoComplete="off"
                  value={end}
                  aria-invalid={Boolean(showError("end"))}
                  onChange={(event) => touch("end", event.target.value.replace(/\D/g, ""), setEnd)}
                  onBlur={() => setTouched((prev) => ({ ...prev, end: true }))}
                  placeholder="658999"
                />
                {showError("end") ? <span className="err-text">{showError("end")}</span> : null}
              </div>
            </div>

            <div className="field">
              <label htmlFor="delay">Delay between requests</label>
              <div className="suffix">
                <input
                  id="delay"
                  type="number"
                  min={MIN_DELAY}
                  max={MAX_DELAY}
                  step="0.5"
                  value={delay}
                  aria-invalid={Boolean(showError("delay"))}
                  onChange={(event) => touch("delay", event.target.value, setDelay)}
                  onBlur={() => setTouched((prev) => ({ ...prev, delay: true }))}
                />
                <span>seconds</span>
              </div>
              {showError("delay") ? (
                <span className="err-text">{showError("delay")}</span>
              ) : (
                <span className="hint">
                  The provider rate-limits aggressively. 3 seconds is the safe default.
                </span>
              )}
            </div>

            <div className="receipt" aria-live="polite">
              <div className="receipt-row">
                <span>MC numbers</span>
                <b>{total ? number(total) : "—"}</b>
              </div>
              <div className="receipt-row">
                <span>Range</span>
                <b>{total ? `${number(start)}–${number(end)}` : "—"}</b>
              </div>
              <div className="receipt-rule" />
              <div className="receipt-row">
                <span>Minimum run time</span>
                <b>{duration ? formatDuration(duration) : "—"}</b>
              </div>
              <div className="meter" style={{ marginTop: 4 }}>
                <div className="meter-bar">
                  <div
                    className="meter-fill"
                    style={{
                      width: `${fill}%`,
                      background: overLimit ? "var(--stamp-fail)" : undefined
                    }}
                  />
                </div>
                <div className="meter-line">
                  <span>{Math.round(fill)}% of the {number(MAX_JOB_SIZE)} limit</span>
                  <span>{number(MAX_JOB_SIZE)} max</span>
                </div>
              </div>
            </div>

            {serverError ? (
              <Notice tone="bad" title="The job was not created">
                {serverError}
              </Notice>
            ) : null}

            {hasErrors ? (
              <p className="err-text" role="status">
                {errors.start || errors.end || errors.delay}
              </p>
            ) : null}
          </div>

          <div className="dialog-foot">
            <button type="button" className="btn" onClick={close} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn btn-solid" disabled={busy || hasErrors}>
              {busy ? <Busy label="Creating job" /> : <Plus size={14} aria-hidden="true" />}
              {busy ? "Creating…" : "Create job"}
            </button>
          </div>
        </form>
      </div>
    </Overlay>
  );
}
