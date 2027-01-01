import { GAP } from "../lib/gap";
import { OriginalWindow, type Original } from "../components/OriginalPage";
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { DataHubHead } from "../components/DataHubHead";
import { PanelShownContext } from "../lib/contextPanel";
import type { CompanyFactRow, CompanySummary, CompanyTransition, FactCitation, FactTrail } from "../types";
import { FactsTable } from "./company/FactsTable";
import { useFactTrailSource } from "./company/useFactTrailSource";
import { STATUS_TEXT, primaryCitation, type FactFilters } from "./company/companyQuery";
import { SimulatedEsg } from "./company/SimulatedEsg";
import { RiskFactorsSection } from "./company/RiskFactorsSection";
import { TransitionSection } from "./company/TransitionSection";
import { apiMessage } from "../lib/apiError";
import { DayField } from "../components/DayField";

// ponytail: one page of 500 facts (the API maximum); add paging when a company carries more.
const LIMIT = 500;

/** `#/companies/<ref>/facts`: one company's current (or as-of) facts and each fact's trail. The list and the ledger are `features/data_hub/companies`. */
export function Company({ companyRef }: { companyRef: string }) {
  return <CompanyView key={companyRef} companyRef={companyRef} />;
}

function CompanyView({ companyRef }: { companyRef: string }) {
  const [company, setCompany] = useState<CompanySummary | null>(null);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<FactFilters>({});
  const [cleared, setCleared] = useState(0); // new day fields, so that a text that is no day goes too
  const [rows, setRows] = useState<CompanyFactRow[] | null>(null);
  const [rowsError, setRowsError] = useState("");
  const [fieldIds, setFieldIds] = useState<string[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [trail, setTrail] = useState<FactTrail | null>(null);
  const [trailError, setTrailError] = useState("");
  const [viewer, setViewer] = useState<Original | null>(null);
  const [transition, setTransition] = useState<CompanyTransition | null>(null);
  const [transitionError, setTransitionError] = useState("");
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    api.getCompany(companyRef).then(
      (c) => {
        setCompany(c);
        document.title = `${c.name} · ARP`;
      },
      (err: Error) => setError(err.message.startsWith("404") ? "notfound" : apiMessage(err)),
    );
  }, [companyRef]);

  useEffect(() => {
    api.getCompanyTransition(companyRef).then(setTransition, (err: Error) => setTransitionError(apiMessage(err)));
  }, [companyRef]);

  useEffect(() => {
    let live = true;
    setRows(null);
    setRowsError("");
    api.getCompanyFacts(companyRef, { ...filters, limit: LIMIT }).then(
      (r) => {
        if (!live) return;
        setRows(r);
        // Fields seen so far stay pickable after narrowing to one.
        setFieldIds((known) => [...new Set([...known, ...r.map((x) => x.field_id)])].sort());
      },
      (err: Error) => live && setRowsError(apiMessage(err)),
    );
    return () => {
      live = false;
    };
  }, [companyRef, filters]);

  useEffect(() => {
    if (selected == null) return;
    let live = true;
    setTrail(null);
    setTrailError("");
    api.getFactTrail(selected).then(
      (t) => live && setTrail(t),
      (err: Error) => live && setTrailError(apiMessage(err)),
    );
    return () => {
      live = false;
    };
  }, [selected]);

  const closeTrail = useCallback(() => {
    setSelected(null);
    opener.current?.focus();
  }, []);

  /** A citation opens the stored document at its page, through the same raw-file route review uses. */
  function openCitation(c: FactCitation) {
    setTrailError("");
    if (c.source_filename) {
      setViewer({
        title: `${c.title}${c.page != null ? ` — p. ${c.page}` : ""}`,
        src: api.documentRawUrl(c.company_id, c.doc_type, c.source_filename), quote: c.quote, page: c.page,
      });
    } else if (c.source_url && /^https?:\/\//i.test(c.source_url)) {
      setViewer({ title: c.title, src: c.source_url, quote: c.quote, page: c.page });
    } else {
      setTrailError(`“${c.title}” has no stored file to open.`);
    }
  }

  const showTrail = useFactTrailSource(selected, trail, trailError, closeTrail, openCitation);
  const panelShown = useContext(PanelShownContext);

  /** A transition figure opens its fact's current primary citation; without one, the fact's trail. */
  function openFact(factId: number, el: HTMLElement) {
    opener.current = el;
    api.getFactTrail(factId).then(
      (t) => {
        const c = primaryCitation(t);
        if (c && (c.source_filename || /^https?:\/\//i.test(c.source_url ?? ""))) openCitation(c);
        else { setSelected(factId); showTrail(); }
      },
      () => { setSelected(factId); showTrail(); }, // the panel shows the error
    );
  }

  const set = (patch: FactFilters) => setFilters((f) => ({ ...f, ...patch }));

  if (error === "notfound") {
    return (
      <div className="page scr-page scr-flat">
        <DataHubHead title="Company not found" />
        <p className="muted">
          No company matches <span className="mono">{companyRef}</span>. <a href="#/companies">Search for a company</a>
        </p>
      </div>
    );
  }

  const counts = company ? Object.entries(company.fact_counts).filter(([, n]) => n) : [];

  return (
    <div className="page scr-page scr-flat company-page">
      <DataHubHead
        title={company?.name ?? companyRef}
      />
      {error && <p className="error-text" role="alert">{error}</p>}
      {company && (
        <>
          <p className="muted company-meta">
            {[company.country, company.sector, company.isic_code && `ISIC ${company.isic_code}`, company.fiscal_year_end && `FY ends ${company.fiscal_year_end}`, ...company.regimes]
              .filter(Boolean)
              .join(GAP) || "No country or sector recorded"}
          </p>
          <dl className="company-ids">
            {company.identifiers.filter((i) => !i.valid_to && !["MERGED_INTO", "USER", "UNIVERSE"].includes(i.scheme)).map((i) => (
              <div key={`${i.scheme}:${i.value}`}>
                <dt>{i.scheme}</dt>
                <dd className="mono">{i.value}</dd>
              </div>
            ))}
          </dl>
          <p className="muted company-counts-label" id="counts-label">Current counts</p>
          <dl className="company-counts" aria-labelledby="counts-label">
            {counts.map(([status, n]) => (
              <div key={status} className={status === "pending_review" ? "awaiting" : undefined}>
                <dt>{STATUS_TEXT[status as CompanyFactRow["status"]]}</dt>
                <dd>{n}</dd>
              </div>
            ))}
            <div className={company.open_review_items ? "awaiting" : undefined}>
              <dt>{company.open_review_items ? <a href="#/review">open review items</a> : "open review items"}</dt>
              <dd>{company.open_review_items}</dd>
            </div>
            <div><dt>documents</dt><dd>{company.documents}</dd></div>
            <div><dt>runs</dt><dd>{company.runs}</dd></div>
          </dl>
          {company.holders_available && company.holders.length > 0 && (
            <p className="muted">
              Held in{" "}
              {company.holders.map((h, i) => (
                <span key={`${h.kind}:${h.holder_id}`} className="mono">
                  {i > 0 && ", "}
                  {h.holder_id}{h.weight_pct != null && ` ${h.weight_pct.toFixed(2)}%`}
                </span>
              ))}{" "}
              <span>(as of {company.holders[0].as_of_date})</span>
            </p>
          )}
        </>
      )}

      {company && <SimulatedEsg companyRef={companyRef} />}

      {company && <TransitionSection data={transition} error={transitionError} onOpenFact={openFact} />}

      {company && (
        <RiskFactorsSection
          companyRef={companyRef}
          onOpenTrail={(id, el) => {
            opener.current = el;
            setSelected(id);
            showTrail();
          }}
        />
      )}

      <section className="split-review-main" aria-labelledby="facts-heading">
        <h2 id="facts-heading">Facts</h2>
        <form className="inline-fields company-filters" onSubmit={(e) => e.preventDefault()}>
          <label className="field-label inline-label">
            Kind
            <select value={filters.kind ?? ""} onChange={(e) => set({ kind: e.target.value })}>
              <option value="">All</option>
              <option value="extracted">Extracted</option>
              <option value="provider">Provider</option>
            </select>
          </label>
          <label className="field-label inline-label">
            Field
            <select value={filters.fieldId ?? ""} onChange={(e) => set({ fieldId: e.target.value })}>
              <option value="">All</option>
              {fieldIds.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
          </label>
          <label className="field-label inline-label">
            Period end
            <DayField key={cleared} value={filters.periodEnd ?? ""} onChange={(periodEnd) => set({ periodEnd })} />
          </label>
          <label className="field-label inline-label">
            As of
            <DayField key={cleared} value={filters.asOf ?? ""} onChange={(asOf) => set({ asOf })} />
          </label>
          {Object.values(filters).some(Boolean) && (
            <button type="button" className="link-button" onClick={() => { setFilters({}); setCleared((n) => n + 1); }}>Clear filters</button>
          )}
        </form>
        <p className="muted" role="status">
          {rowsError ? "" : rows == null ? <span className="loading">Loading…</span> : `${rows.length}${rows.length === LIMIT ? "+" : ""} ${rows.length === 1 ? "fact" : "facts"}${filters.asOf ? ` as they stood on ${filters.asOf}` : ", current values"}`}
        </p>
        {rowsError && <p className="error-text" role="alert">{rowsError}</p>}
        {rows && rows.length > 0 && (
          <FactsTable
            rows={rows}
            selected={selected}
            onSelect={(id, el) => {
              opener.current = el;
              if (id === selected && panelShown) { setSelected(null); return; }
              setSelected(id);
              showTrail();
            }}
          />
        )}
      </section>
      {viewer && <OriginalWindow {...viewer} onClose={() => setViewer(null)} />}
    </div>
  );
}
