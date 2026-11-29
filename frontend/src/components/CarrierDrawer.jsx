import { X } from "lucide-react";
import { formatDate, formatDateTime, humanize, number } from "../format.js";
import { Copyable, Overlay, useHeadingId } from "./ui.jsx";

function Def({ label, value, mono }) {
  const empty = value === null || value === undefined || value === "";
  return (
    <div className="def">
      <span>{label}</span>
      <b className={mono ? "mono" : undefined}>{empty ? "—" : String(value)}</b>
    </div>
  );
}

function AddressDef({ label, address }) {
  if (!address) return <Def label={label} value={null} />;
  const cityState = [address.city, address.state].filter(Boolean).join(", ");
  const tail = [cityState, address.zip, address.country].filter(Boolean).join(" ");
  const text = [address.street, tail].filter(Boolean).join(", ");
  return <Def label={label} value={text || null} />;
}

function AuthorityCell({ label, value }) {
  const state = (value || "unknown").toLowerCase();
  return (
    <div className="authority-cell">
      <span>{label}</span>
      <b className={`a-${state}`}>{humanize(value || "unknown")}</b>
    </div>
  );
}

function Evidence({ rows }) {
  if (!rows?.length) return <p className="hint">No historical filings returned.</p>;
  return (
    <div className="ledger-wrap">
      <table className="ledger">
        <thead>
          <tr>
            <th>Authority</th>
            <th>Action</th>
            <th>Disposition</th>
            <th>Date</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={`${row.authority_description || row.license_type}-${index}`}>
              <td>{row.authority_description || row.license_type || "—"}</td>
              <td>{row.original_action || row.order_type || "—"}</td>
              <td>{row.disposition || "—"}</td>
              <td className="mono">
                {formatDate(
                  row.disposition_date || row.effective_date || row.served_date || row.original_date
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Full carrier record, ordered the way an operator verifies a carrier:
 * who they are, what authority they hold now, what they held before, insurance.
 */
export default function CarrierDrawer({ record, onClose }) {
  const headingId = useHeadingId();
  if (!record) return null;

  const company = record.company || {};
  const classification = record.business_classification || {};
  const authority = record.authority || {};
  const insurance = record.insurance || {};
  const fleet = record.fleet || {};
  const contact = record.contact || {};
  const operations = record.operations || {};
  const dates = record.dates || {};
  const evidence = classification.historical_evidence || {};
  const history = [...(evidence.carrier || []), ...(evidence.broker || [])];

  return (
    <Overlay open onClose={onClose} align="right" labelledBy={headingId}>
      <aside className="drawer">
        <div className="drawer-head">
          <div style={{ minWidth: 0 }}>
            <div className="eyebrow">
              <span>MC {record.mc_number}</span>
              <span aria-hidden="true">·</span>
              <span>USDOT {record.dot_number || "—"}</span>
            </div>
            <h2 id={headingId}>{company.legal_name || "Company name unavailable"}</h2>
            <p>{company.dba_name ? `DBA ${company.dba_name}` : "No DBA on record"}</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close record">
            <X size={16} />
          </button>
        </div>

        <div className="drawer-body">
          <section className="spec">
            <h4>Classification</h4>
            <div className="authority-row">
              <div className="authority-cell">
                <span>Business role</span>
                <b style={{ textTransform: "none", color: "var(--ink)" }}>
                  {classification.display_label || "Unclassified"}
                </b>
              </div>
              <AuthorityCell label="Registration" value={company.registration_status} />
              <div className="authority-cell">
                <span>Organization</span>
                <b style={{ textTransform: "none", color: "var(--ink)" }}>
                  {company.business_organization || "—"}
                </b>
              </div>
            </div>
            <p className="hint" style={{ marginTop: 7 }}>
              {classification.classification_note}
            </p>
          </section>

          <section className="spec">
            <h4>Current authority</h4>
            <div className="authority-row">
              <AuthorityCell label="Common carrier" value={authority.common} />
              <AuthorityCell label="Contract carrier" value={authority.contract} />
              <AuthorityCell label="Broker" value={authority.broker} />
            </div>
            {classification.pending_roles?.length ? (
              <p className="hint" style={{ marginTop: 7 }}>
                Pending applications: {classification.pending_roles.join(", ")}. Pending authority
                is not active authority.
              </p>
            ) : null}
          </section>

          {history.length ? (
            <section className="spec">
              <h4>Historical authority</h4>
              <p className="hint" style={{ marginBottom: 7 }}>
                Granted or revoked in the past. Not current authority.
              </p>
              <Evidence rows={history} />
            </section>
          ) : null}

          <section className="spec">
            <h4>Insurance filings</h4>
            <div className="defs">
              <Def label="Status" value={insurance.display_label} />
              <Def label="Returned filings" value={number(insurance.filings?.length || 0)} mono />
              <Def label="Pending filings" value={number(insurance.pending_filings?.length || 0)} mono />
              <Def label="BIPD indicator" value={insurance.indicators?.bipd_file} mono />
              <Def label="Cargo indicator" value={insurance.indicators?.cargo_file} mono />
              <Def label="Bond required" value={insurance.indicators?.bond_required} mono />
            </div>
            <p className="hint" style={{ marginTop: 7 }}>
              {insurance.verification_note}
            </p>
          </section>

          <section className="spec">
            <h4>Fleet</h4>
            <div className="defs">
              <Def label="Drivers" value={fleet.drivers} mono />
              <Def label="CDL drivers" value={fleet.cdl_drivers} mono />
              <Def label="Power units" value={fleet.power_units} mono />
              <Def
                label="Tractors owned / leased"
                value={`${fleet.tractors?.owned ?? "—"} / ${fleet.tractors?.leased ?? "—"}`}
                mono
              />
              <Def
                label="Trucks owned / leased"
                value={`${fleet.trucks?.owned ?? "—"} / ${fleet.trucks?.leased ?? "—"}`}
                mono
              />
              <Def
                label="Trailers owned / leased"
                value={`${fleet.trailers?.owned ?? "—"} / ${fleet.trailers?.leased ?? "—"}`}
                mono
              />
            </div>
          </section>

          <section className="spec">
            <h4>Contact</h4>
            <div className="defs">
              <Def label="Phone" value={contact.phone} mono />
              <Def label="Email" value={contact.email} />
              <Def label="Fax" value={contact.fax} mono />
              <Def label="Website" value={contact.website} />
              <Def label="Officer 1" value={contact.officer_1} />
              <Def label="Officer 2" value={contact.officer_2} />
              <Def label="Officer 3" value={contact.officer_3} />
            </div>
          </section>

          <section className="spec">
            <h4>Addresses</h4>
            <div className="defs">
              <AddressDef label="Physical" address={record.address?.physical} />
              <AddressDef label="Mailing" address={record.address?.mailing} />
            </div>
          </section>

          <section className="spec">
            <h4>Operations and registration</h4>
            <div className="defs">
              <Def label="Operation type" value={operations.type} />
              <Def label="Operation class" value={operations.class} />
              <Def label="MCS-150 date" value={formatDate(dates.mcs150)} mono />
              <Def label="Registered since" value={formatDate(dates.registered_since)} mono />
              <Def
                label="Reported mileage"
                value={dates.reported_mileage ? number(dates.reported_mileage) : null}
                mono
              />
              <Def label="Mileage year" value={dates.reported_mileage_year} mono />
            </div>
          </section>

          {record.cargo?.length ? (
            <section className="spec">
              <h4>Cargo carried</h4>
              <div className="chips">
                {record.cargo.map((item) => (
                  <span className="chip" key={item}>
                    {item}
                  </span>
                ))}
              </div>
            </section>
          ) : null}
        </div>

        <div className="drawer-foot">
          <span>
            Retrieved via CarrierCHK
            {record.source_metadata?.source_updated_at
              ? ` · source updated ${formatDateTime(record.source_metadata.source_updated_at)}`
              : ""}
          </span>
          <Copyable value={record.mc_number} label="MC number" />
        </div>
      </aside>
    </Overlay>
  );
}
