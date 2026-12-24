import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { detailOf } from "../../../lib/board";
import { useDebounced } from "../../../lib/useDebounced";
import { useEngagementList, useListChange } from "./api";
import { isComplete, millions, type ThemesForm } from "./engagementList";
import { ThemePick } from "./ThemePick";
import { Icon } from "../../../components/Icon";

const SEARCH_DELAY_MS = 250;
const HITS_SHOWN = 8;
export type Picked = { id: string; name: string; isin: string | null };
const EMPTY: ThemesForm = { themes: [], individual_theme: "", reason: "" };

/** Finds a company of the registry by name, ISIN or LEI. */
export function FindCompany({ onPick }: { onPick: (company: Picked) => void }) {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), SEARCH_DELAY_MS);
  const hits = useQuery({ queryKey: ["companies", "search", q], queryFn: () => api.searchCompanies(q), enabled: q.length > 1 });
  const found = (hits.data ?? []).slice(0, HITS_SHOWN);
  return (
    <div className="dk-find">
      <input type="search" autoFocus aria-label="Company" placeholder="Name, ISIN or LEI" value={typed} onChange={(e) => setTyped(e.target.value)} />
      {q.length > 1 && (
        <ul aria-label="Companies found">
          {found.map((c) => {
            const isin = c.identifiers.find((i) => i.scheme === "ISIN")?.value ?? null;
            return <li key={c.id}><button type="button" onClick={() => onPick({ id: c.id, name: c.name, isin })}>{c.name}<span className="muted">{[isin, c.country].filter(Boolean).join(", ")}</span></button></li>;
          })}
          {found.length === 0 && <li className="muted" role="status">{hits.isError ? "The search did not work." : hits.isSuccess ? "No company matches." : "Searching…"}</li>}
        </ul>
      )}
    </div>
  );
}

function FromHoldings({ year, company }: { year: number; company: Picked }) {
  const held = useEngagementList(year, "held");
  const row = held.data?.companies.find((c) => c.company_uuid === company.id);
  return (
    <dl className="dk-holding">
      <div><dt>ISIN</dt><dd>{company.isin ?? "—"}</dd></div>
      {row && <div><dt>Portfolios</dt><dd>{row.portfolios}</dd></div>}
      {row && <div><dt>Held</dt><dd>€{millions(row.held_eur ?? 0)}m</dd></div>}
      {held.isSuccess && !row && <p className="muted">No portfolio holds this company. It can be added all the same.</p>}
    </dl>
  );
}

type Props = { year: number; seesHoldings: boolean; company: Picked | null; onAdded: (company: Picked) => void; onCancel: () => void };

/** `Add company`: the company comes from the registry, the themes and the reason from a person. */
export function AddCompany({ year, seesHoldings, company: start, onAdded, onCancel }: Props) {
  const [company, setCompany] = useState(start);
  const [form, setForm] = useState(EMPTY);
  const [lead, setLead] = useState("");
  const add = useListChange(year);
  const submit = () => company && add.mutate(
    { kind: "add", body: { company_uuid: company.id, themes: form.themes, individual_theme: form.individual_theme, why: form.reason, lead } }, { onSuccess: () => onAdded(company) });
  return (
    <form className="dk-add" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="dk-row">
        <span>Company</span>
        {company ? <p className="dk-picked"><b>{company.name}</b><button type="button" className="link-button" onClick={() => setCompany(null)}>Choose another</button></p> : <FindCompany onPick={setCompany} />}
      </div>
      {company && <div className="dk-row"><span>{seesHoldings ? "From the holdings" : "Identifier"}</span>
        {seesHoldings ? <FromHoldings year={year} company={company} /> : <p>{company.isin ?? "No ISIN stored"}</p>}</div>}
      <ThemePick value={form} onChange={setForm} />
      <label className="field-label">Why<textarea rows={2} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
      <label className="field-label">Lead<input value={lead} placeholder="Optional" onChange={(e) => setLead(e.target.value)} /></label>
      {add.isError && <p className="error-text" role="alert">{detailOf(add.error)}</p>}
      <div className="dk-actions">
        <button type="submit" className="btn-primary" disabled={!company || !isComplete(form) || add.isPending} aria-busy={add.isPending}><Icon name="Add" />Add to list</button>
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
