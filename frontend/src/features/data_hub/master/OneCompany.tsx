import { useContext, useState, type ReactNode } from "react";
import { PageBar } from "../../../components/PageBar";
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
        <PageBar title={company?.name ?? "Company"} above={[{ label: "Security Master", href: "#/securityMaster?tab=companies" }]} />
        <div className="page-sub sm-sub">
          {company && <p>{[company.sector, company.country].filter(Boolean).join(", ") || "Sector and country are not known"}</p>}
          {company && <div className="scr-actions"><a className="wg-button" href={ledgerHref(company.company_id)}><Icon name="Company" />Open company page</a><button type="button" onClick={() => setOpen("new")}><Icon name="Add" />Add identifier</button></div>}
        </div>
      </header>
      {message}
      {!company ? <NotRead query={query} what="the company" /> : (
        <div className="sm-company">
          <div className="sm-main">
            <h2>Identifiers</h2>
            {company.identifiers.length === 0 ? <p className="muted">None yet.</p> : (
              <div className="table-wrap pf-scroll">
                <table className="data-table pf-table pf-figures phone-rows">
                  <thead><tr><th>Kind</th><th>Value</th><th>Valid from</th><th>Valid to</th><th><span className="visually-hidden">Correct</span></th></tr></thead>
                  <tbody>
                    {company.identifiers.map((i) => (
                      <tr key={i.identifier_id}>
                        <td data-name>{schemeName(i.scheme)}</td><td className="mono" data-label="Value">{i.value}</td><td data-label="Valid from">{dateText(i.valid_from)}</td><td data-label="Valid to">{i.valid_to ? dateText(i.valid_to) : "Open"}</td>
                        <td data-do>{!i.valid_to && <button type="button" className="secondary" aria-label={`Correct ${i.value}`} onClick={() => setOpen(i)}><Icon name="Edit" />Correct</button>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <h2>Changes</h2>
            {!changes.data ? <NotRead query={changes} what="the changes" /> : changes.data.length === 0 ? <p className="muted">No changes yet. Every correction is kept here with name and date.</p> : <ChangeTable changes={changes.data} />}
          </div>
          <aside className="sm-cards" aria-label="About the company">
            <section className="card" data-box="card">
              <h2><Icon name="Company" />Company</h2>
              <dl className="pf-facts sm-facts">
                <div><dt>Country</dt><dd>{company.country ?? "Not known"}</dd></div>
                <div><dt>Sector</dt><dd>{company.sector ?? "Not known"}</dd></div>
                <div><dt>On the restricted list</dt><dd>{company.restricted ? "Yes" : "No"}</dd></div>
              </dl>
            </section>
            <section className="card" data-box="card">
              <h2><Icon name="Portfolio" />Held in</h2>
              {company.held_in === null ? <p className="muted">Needs holdings access.</p> : company.held_in.length === 0 ? <p className="muted">No portfolio holds it.</p> : (
                <dl className="pf-facts sm-figures">{company.held_in.map((h) => <div key={`${h.portfolio}/${h.security}`}><dt title={h.security}>{h.portfolio}</dt><dd>{euros(h.value_eur)}</dd></div>)}</dl>
              )}
            </section>
          </aside>
        </div>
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
