import { useContext, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { PanelHideContext } from "../../../lib/contextPanel";
import { dateText } from "../../../lib/runs";
import { ledgerHref } from "../companies/ledgerFormat";
import { IdentifierPanel } from "./IdentifierPanel";
import { companyChangesQuery, companyQuery, schemeName, type Identifier } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { ChangeTable, NotRead, euros } from "./Shared";
import { Icon } from "../../../components/Icon";

/** One company: its master data, identifiers with their validity, where it is held and what was changed. */
export function OneCompany({ companyId, message, onDone }: { companyId: string; message: ReactNode; onDone: Done }) {
  const query = useQuery(companyQuery(companyId));
  const changes = useQuery(companyChangesQuery(companyId));
  const [open, setOpen] = useState<Identifier | "new" | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const company = query.data;
  return (
    <>
      <header>
        <div className="page-bar"><h1>{company?.name ?? "Security Master"}</h1></div>
        <div className="page-sub">
          <p className="page-what"><a href="#/securityMaster?tab=companies">Back to all companies</a></p>
          {company && <div className="scr-actions"><a className="wg-button" href={ledgerHref(company.company_id)}>Open in Companies</a><button type="button" onClick={() => setOpen("new")}><Icon name="Add" />Add identifier</button></div>}
        </div>
      </header>
      {message}
      {!company ? <NotRead query={query} what="the company" /> : (
        <>
          <dl className="pf-facts sm-facts">
            <div><dt>Country</dt><dd>{company.country ?? "Not known"}</dd></div>
            <div><dt>Sector</dt><dd>{company.sector ?? "Not known"}</dd></div>
            <div><dt>Restricted</dt><dd>{company.restricted ? "Yes" : "No"}</dd></div>
          </dl>
          <h2>Identifiers</h2>
          {company.identifiers.length === 0 ? <p className="muted">None yet.</p> : (
            <div className="table-wrap pf-scroll">
              <table className="data-table pf-table pf-figures">
                <thead><tr><th>Value</th><th>Correct</th><th>Kind</th><th>Valid from</th><th>Valid to</th></tr></thead>
                <tbody>
                  {company.identifiers.map((i) => (
                    <tr key={i.identifier_id}>
                      <td>{i.value}</td>
                      <td>{!i.valid_to && <button type="button" className="link-button" aria-label={`Correct ${i.value}`} onClick={() => setOpen(i)}>Correct</button>}</td>
                      <td>{schemeName(i.scheme)}</td><td>{dateText(i.valid_from)}</td><td>{i.valid_to ? dateText(i.valid_to) : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h2>Held in</h2>
          {company.held_in === null ? <p className="muted">Needs holdings access.</p> : company.held_in.length === 0 ? <p className="muted">No portfolio holds it.</p> : (
            <div className="table-wrap pf-scroll">
              <table className="data-table pf-table pf-figures">
                <thead><tr><th>Portfolio</th><th>Security</th><th className="r">Value</th></tr></thead>
                <tbody>{company.held_in.map((h) => <tr key={`${h.portfolio}/${h.security}`}><td>{h.portfolio}</td><td>{h.security}</td><td className="r">{euros(h.value_eur)}</td></tr>)}</tbody>
              </table>
            </div>
          )}
          <h2>Changes</h2>
          {!changes.data ? <NotRead query={changes} what="the changes" /> : changes.data.length === 0 ? <p className="muted">No changes yet.</p> : <ChangeTable changes={changes.data} />}
        </>
      )}
      {company && open && (
        <IdentifierPanel
          key={open === "new" ? "new" : open.identifier_id}
          companyId={company.company_id}
          identifier={open === "new" ? null : open}
          onDone={(text, made) => { setOpen(null); onDone(text, made); }}
          onClose={() => { setOpen(null); hidePanel(); }}
        />
      )}
    </>
  );
}
