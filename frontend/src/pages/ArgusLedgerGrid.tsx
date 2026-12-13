import "../styles/ledgerGrid.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { API_BASE, type GridQuery, api, downloadFile } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { type GridCell, STATUS_LABEL, STATUS_ORDER, cellIndex, cellKey, cellText, reviewHref, runHref } from "../lib/ledgerGrid";
import { ledgerHref } from "../lib/argusLedger";
import type { ItemContext, LedgerGrid, SchemaOverviewRow } from "../types";

const MAX_COMPANIES = 200; // the API shows at most this many company columns

type Picked = { cell: GridCell; company: string; field: string; opener: HTMLElement };

function Dot({ status, label }: { status: GridCell["status"]; label?: boolean }) {
  return <span className="ledger-dot" data-status={status} {...(label ? { role: "img", "aria-label": STATUS_LABEL[status] } : { "aria-hidden": true })} />;
}

/** The first quote and where it stands for one cell; closes on Escape and gives the focus back to the cell. */
function SourcePanel({ picked, onClose }: { picked: Picked; onClose: () => void }) {
  const { cell } = picked;
  const [context, setContext] = useState<ItemContext | "failed" | null>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let live = true;
    setContext(null);
    api.getItemContext(cell.run_id, cell.item_key).then((c) => live && setContext(c), () => live && setContext("failed"));
    return () => { live = false; };
  }, [cell.run_id, cell.item_key]);
  useEffect(() => closeButton.current?.focus(), [cell]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const quote = context && context !== "failed" ? context.evidence[0] : undefined;
  const where = quote && [quote.title ?? quote.source_filename, quote.page !== null && `page ${quote.page}`].filter(Boolean).join(", ");
  return (
    <aside className="ledger-source" aria-label="Source">
      <header>
        <h2>{picked.company} · {picked.field}</h2>
        <button type="button" className="secondary" ref={closeButton} onClick={onClose}>Close</button>
      </header>
      <p className="mono">{cell.year}</p>
      <p><Dot status={cell.status} /> {cellText(cell)} <span className="muted">{STATUS_LABEL[cell.status]}</span></p>
      {context === null && <p className="muted" role="status">Loading…</p>}
      {context === "failed" && <p className="error-text" role="alert">The source could not be loaded.</p>}
      {quote && <blockquote>{quote.quote}</blockquote>}
      {where && <p className="muted">{where}</p>}
      <a href={cell.status === "needs_you" ? reviewHref(cell) : runHref(cell)}>{cell.status === "needs_you" ? "Open in Review" : "Open the run"}</a>
    </aside>
  );
}

function GridTable({ grid, filter, onlyMine, onPick }: { grid: LedgerGrid; filter: string; onlyMine: boolean; onPick: (p: Picked) => void }) {
  const cells = useMemo(() => cellIndex(grid), [grid]);
  const needle = filter.trim().toLowerCase();
  const companies = grid.companies.filter((c) => c.name.toLowerCase().includes(needle));
  return (
    <div className="ledger-grid-scroll">
      <table className="ledger-grid-table">
        <caption>Values for {grid.year}</caption>
        <thead>
          <tr>
            <th scope="col">Field</th>
            {companies.map((c) => <th key={c.company_id} scope="col"><a href={ledgerHref(c.company_id)}>{c.name}</a></th>)}
          </tr>
        </thead>
        <tbody>
          {grid.fields.map((f) => (
            <tr key={f.field_id}>
              <th scope="row">{f.name}</th>
              {companies.map((c) => {
                const cell = cells.get(cellKey(c.company_id, f.field_id));
                if (!cell) return <td key={c.company_id} className="ledger-cell-none">—</td>;
                if (onlyMine && cell.status !== "needs_you") return <td key={c.company_id} />;
                return (
                  <td key={c.company_id}>
                    <button type="button" className="ledger-cell" onClick={(e) => onPick({ cell, company: c.name, field: f.name, opener: e.currentTarget })}>
                      <Dot status={cell.status} label />
                      <span>{cellText(cell)}</span>
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** #/argus/ledger without a company: one year of extracted values across companies. Reads only, never polls. */
export function LedgerGridView() {
  const [schemas, setSchemas] = useState<SchemaOverviewRow[]>([]);
  const [schemaId, setSchemaId] = useState("");
  const [query, setQuery] = useState<GridQuery>({ year: null, fields: null });
  const [grid, setGrid] = useState<LedgerGrid | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [onlyMine, setOnlyMine] = useState(false);
  const [picked, setPicked] = useState<Picked | null>(null);
  const latestPick = useRef(0); // only the newest schema choice sets the query

  useEffect(() => {
    api.schemasOverview().then((rows) => setSchemas([...rows].sort((a, b) => a.name.localeCompare(b.name))), () => {});
  }, []);
  useEffect(() => {
    let live = true;
    api.getLedgerGrid(query).then(
      (g) => { if (live) { setGrid(g); setError(null); } },
      (err) => { if (live) setError(errorDetail(err as Error)); },
    );
    return () => { live = false; };
  }, [query]);

  const year = grid?.year ?? null; // the answer's year: the select shows it, and the next request sends it
  const chooseSchema = (id: string) => {
    const n = ++latestPick.current;
    setSchemaId(id);
    setPicked(null);
    if (!id) { setQuery({ year, fields: null }); return; }
    api.getSchema(id).then(
      (s) => { if (n === latestPick.current) setQuery({ year, fields: s.fields.map((f) => f.field_id) }); },
      (err) => setError(errorDetail(err as Error)),
    );
  };
  const csvPath = api.ledgerGridCsvPath({ ...query, year });
  const closePanel = useCallback(() => { if (picked?.opener.isConnected) picked.opener.focus(); setPicked(null); }, [picked]);

  return (
    <section className="ledger-grid" aria-label="Values across companies">
      <div className="ledger-grid-filters">
        <div>
          <label htmlFor="ledger-what">What</label>
          <select id="ledger-what" value={schemaId} onChange={(e) => chooseSchema(e.target.value)}>
            <option value="">All fields</option>
            {schemas.map((s) => <option key={s.schema_id} value={s.schema_id}>{s.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ledger-year">Year</label>
          <select id="ledger-year" value={year ?? ""} disabled={!grid?.years.length} onChange={(e) => { setPicked(null); setQuery({ ...query, year: Number(e.target.value) }); }}>
            {grid?.years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ledger-filter">Filter companies</label>
          <input id="ledger-filter" type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </div>
        <label className="ledger-grid-check"><input type="checkbox" checked={onlyMine} onChange={(e) => setOnlyMine(e.target.checked)} /> Only what needs me</label>
        <a href={csvPath} onClick={(e) => { e.preventDefault(); downloadFile(`${API_BASE}${csvPath}`, `company-ledger-${year}.csv`).catch((err) => setError(errorDetail(err as Error))); }}>Download CSV</a>
      </div>
      <ul className="ledger-grid-legend" aria-label="Legend">
        {STATUS_ORDER.map((s) => <li key={s}><Dot status={s} /> {STATUS_LABEL[s]}</li>)}
      </ul>
      {error && <p className="error-text" role="alert">The values could not be loaded: {error}.</p>}
      {!grid && !error && <p className="muted" role="status">Loading…</p>}
      {grid && grid.years.length === 0 && (
        <p className="muted">{schemaId ? "No company has values for this schema yet. Pick another schema or All fields." : "No extracted values yet. Start an extraction run to fill the ledger."}</p>
      )}
      {grid && grid.years.length > 0 && (
        <div className={`ledger-grid-body${picked ? " has-source" : ""}`}>
          <div>
            <GridTable grid={grid} filter={filter} onlyMine={onlyMine} onPick={setPicked} />
            <p className="muted">— means this field was not extracted for that company yet.</p>
            {grid.companies_total > MAX_COMPANIES && <p className="muted">Showing {MAX_COMPANIES} of {grid.companies_total} companies. Filter or pick a schema to see the rest.</p>}
          </div>
          {picked && <SourcePanel picked={picked} onClose={closePanel} />}
        </div>
      )}
    </section>
  );
}
