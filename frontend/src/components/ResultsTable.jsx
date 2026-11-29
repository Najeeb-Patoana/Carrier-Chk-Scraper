import { memo } from "react";
import { ArrowUpRight } from "lucide-react";
import { LOOKUP_STATUS_LABELS, humanize, number } from "../format.js";
import { SkeletonRows, Void } from "./ui.jsx";

function Role({ record }) {
  const status = record.lookup_status || "unknown";
  if (status !== "success") {
    return <span className="muted">{LOOKUP_STATUS_LABELS[status] || humanize(status)}</span>;
  }
  return <span>{record.business_classification?.display_label || "Unclassified"}</span>;
}

const AUTHORITY_SHORT = [
  ["common", "C", "Common authority"],
  ["contract", "K", "Contract authority"],
  ["broker", "B", "Broker authority"]
];

/**
 * Authority at a glance: one dot per authority type, coloured by state.
 * Initials alone ("I / N / N") are unreadable when scanning a long ledger.
 */
function AuthorityCell({ authority }) {
  if (!authority || authority.common === undefined) return <span className="muted">—</span>;
  return (
    <span className="auth-dots">
      {AUTHORITY_SHORT.map(([key, letter, title]) => {
        const state = authority[key] || "unknown";
        return (
          <span key={key} className={`auth-dot a-${state}`} title={`${title}: ${humanize(state)}`}>
            {letter}
          </span>
        );
      })}
    </span>
  );
}

/**
 * Results ledger. Server-side pagination means this only ever renders one page,
 * so rows stay stable and the DOM stays small on 5,000-record jobs.
 * Authority is shown as C / K / B status initials — common, contract, broker —
 * with the full wording in the record drawer.
 */
function ResultsTable({ records, loading, onOpen, emptyTitle, emptyText, emptyAction }) {
  if (loading && !records.length) {
    return <SkeletonRows rows={6} columns={5} />;
  }

  if (!records.length) {
    return (
      <Void title={emptyTitle} action={emptyAction}>
        {emptyText}
      </Void>
    );
  }

  return (
    <div className="ledger-wrap">
      <table className="ledger">
        <caption className="visually-hidden">Carrier lookup results</caption>
        <thead>
          <tr>
            <th scope="col">MC</th>
            <th scope="col">Company</th>
            <th scope="col">Business role</th>
            <th scope="col">Reg.</th>
            <th scope="col" title="Common, contract and broker authority">
              Authority
            </th>
            <th scope="col">Insurance</th>
            <th scope="col" className="acts">
              <span className="visually-hidden">Open record</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {records.map((record) => {
            const company = record.company || {};
            const isSuccess = record.lookup_status === "success";
            return (
              <tr
                key={record.mc_number}
                className="clickable"
                onClick={() => onOpen(record)}
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onOpen(record);
                  }
                }}
              >
                <td>
                  <span className="id">{record.mc_number}</span>
                  <span className="sub">{record.dot_number ? `DOT ${record.dot_number}` : "—"}</span>
                </td>
                <td>
                  <span>{isSuccess ? company.legal_name || "Company unavailable" : "—"}</span>
                  <span className="sub">
                    {isSuccess ? company.dba_name || "no dba" : LOOKUP_STATUS_LABELS[record.lookup_status]}
                  </span>
                </td>
                <td>
                  <Role record={record} />
                </td>
                <td>
                  {isSuccess ? (
                    <span className={`a-${company.registration_status || "unknown"}`}>
                      {humanize(company.registration_status)}
                    </span>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td>{isSuccess ? <AuthorityCell authority={record.authority} /> : <span className="muted">—</span>}</td>
                <td>
                  <span style={{ fontSize: 12, color: "var(--ink-2)" }}>
                    {isSuccess ? record.insurance?.display_label || "—" : "—"}
                  </span>
                </td>
                <td className="acts">
                  <ArrowUpRight size={13} className="muted" aria-hidden="true" />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default memo(ResultsTable);

export function LedgerFooter({ total, offset, pageSize, onPage }) {
  if (!total) return null;
  const first = offset + 1;
  const last = Math.min(offset + pageSize, total);
  const page = Math.floor(offset / pageSize) + 1;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="ledger-foot">
      <span>
        {number(first)}–{number(last)} of {number(total)}
      </span>
      <div className="pager">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPage(offset - pageSize)}
          disabled={offset <= 0}
        >
          Prev
        </button>
        <span>
          {page}/{pages}
        </span>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPage(offset + pageSize)}
          disabled={last >= total}
        >
          Next
        </button>
      </div>
    </div>
  );
}
