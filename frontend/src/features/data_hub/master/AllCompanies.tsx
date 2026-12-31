import { useContext, useState } from "react";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../api/client";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { FileLink } from "../../../components/FileLink";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useSearchInAddress } from "../../../lib/useAddressSearch";
import { useDebounced } from "../../../lib/useDebounced";
import type { S, Served } from "../../../types";
import { FigureTable, type Column } from "../portfolios/FigureTable";
import { CompanyForm } from "./CompanyForm";
import { SCHEMES, companiesQuery, schemeName } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { NotRead, plural } from "./Shared";
import { Icon } from "../../../components/Icon";

type Row = Served<S["MasterRow"]> & { key: string; label: string };
const COLUMNS: Column<Row>[] = [
  { label: "Country", text: (r) => r.country ?? "–" },
  { label: "Sector", text: (r) => r.sector ?? "–" },
  { label: "Identifiers", text: (r) => SCHEMES.filter((s) => r.identifiers.some((i) => i.scheme === s && !i.valid_to)).map(schemeName).join(", ") || "–" },
];
const companyHref = (companyId: string) => `#/securityMaster?tab=companies&company=${companyId}`;

/** Every company: search, filter, export, create one. */
export function AllCompanies({ onDone }: { onDone: Done }) {
  const [typed, setTyped] = useSearchInAddress();
  const [sector, setSector] = useState("");
  const [country, setCountry] = useState("");
  const [creating, setCreating] = useState(false);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setCreating(false); hidePanel(); };
  const filter = { q: useDebounced(typed.trim(), 300), sector, country };
  const list = useInfiniteQuery({ ...companiesQuery(filter), placeholderData: keepPreviousData });
  const page = list.data?.pages[0];
  const rows = (list.data?.pages ?? []).flatMap((p) => p.rows.map((r) => ({ ...r, key: r.company_id, label: r.name })));
  const file = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
  const pick = (label: string, all: string, value: string, options: string[], set: (value: string) => void) => (
    <label className="pf-field">{label}<select value={value} onChange={(e) => set(e.target.value)}><option value="">{all}</option>{options.map((o) => <option key={o}>{o}</option>)}</select></label>
  );
  return (
    <>
      <div className="pf-filters">
        <label className="pf-field pf-wide">Search<input type="search" placeholder="Name, ISIN, LEI, CIK or ticker" aria-busy={list.isPlaceholderData} value={typed} onChange={(e) => setTyped(e.target.value)} /></label>
        {pick("Sector", "All sectors", sector, page?.sectors ?? [], setSector)}
        {pick("Country", "All countries", country, page?.countries ?? [], setCountry)}
        <span className="pf-end wg-actions">
          <FileLink className="wg-button" name="security-master.csv" url={`${API_BASE}/api/data-hub/master/companies.csv?${file}`}><Icon name="Download" />Export</FileLink>
          <a className="wg-button" href="#/feeds/load/security_master">Load file</a>
          <button type="button" onClick={() => setCreating(true)}><Icon name="Add" />Create a company</button>
        </span>
      </div>
      {!page && <NotRead query={list} what="the companies" />}
      {page && rows.length === 0 && (
        <p>{filter.q ? `No company for “${filter.q}”. ARP searched names, ISIN, LEI, CIK and ticker, also ended ones.` : "No company here."}</p>
      )}
      {page && rows.length > 0 && (
        <>
          <p className="muted sm-count" role="status">{plural(page.total, "company", "companies")}</p>
          <FigureTable name="Company" rows={rows} columns={COLUMNS} hrefOf={(r) => companyHref(r.company_id)} logoOf={(r) => r.company_id} />
          {list.hasNextPage && <button type="button" className="sm-more" disabled={list.isFetchingNextPage} aria-busy={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show 100 more</button>}
        </>
      )}
      {creating && <SidePanel title="Create a company" tab="Company" onClose={close}><CompanyForm submit="Create" onDone={(text, changes) => { setCreating(false); onDone(text, changes); }} onCancel={close} /></SidePanel>}
    </>
  );
}
