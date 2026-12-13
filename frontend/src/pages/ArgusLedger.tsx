import "../styles/argusLedger.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { cellText, changeText, issuerRef, ledgerCsv, ledgerHref, ledgerYears, metaLine, series, verdictHref } from "../lib/argusLedger";
import { useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { useMe } from "../lib/reviewer";
import { SourcePane } from "../components/review/ItemPanel";
import { ValueTrace } from "../components/TraceLines";
import { LedgerGridView } from "./ArgusLedgerGrid";
import { openNewFlow } from "./ArgusStart";
import type { CompanyRating, Ledger, LedgerCompany, LedgerSource } from "../types";

/** The value the panel shows: a field and a year of the table. */
type Pick = { fieldId: string; year: string };
type Row = Ledger["rows"][number];

const MIN_LETTERS = 2;

/** `Switch company: name, ticker, LEI`: three letters list the companies of Argus runs that match. */
function CompanySwitch() {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<LedgerCompany[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0); // only the newest search's answer is shown
  const typed = q.trim();

  useEffect(() => {
    const n = ++latest.current;
    if (typed.length < MIN_LETTERS) { setHits(null); return; }
    api.searchArgusLedger(typed).then(
      (r) => { if (n === latest.current) { setHits(r); setError(null); } },
      (err) => { if (n === latest.current) setError(errorDetail(err as Error)); },
    );
  }, [typed]);

  return (
    <div className="argus-ledger-switch">
      <input type="search" aria-label="Switch company: name, ticker, LEI" placeholder="Switch company: name, ticker, LEI" value={q} onChange={(e) => setQ(e.target.value)} />
      {error && <p className="error-text" role="alert">{error}</p>}
      {hits && (
        <ul aria-label="Matching companies">
          {hits.length === 0 && <li className="muted">No company of an Argus run matches.</li>}
          {hits.map((c) => (
            <li key={c.company_id}>
              <a href={ledgerHref(c.company_id)}>{c.name}</a>{c.ticker && <span className="muted mono"> {c.ticker}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function download(l: Ledger) {
  const href = URL.createObjectURL(new Blob([ledgerCsv(l) + "\n"], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = href;
  link.download = `${l.company_id}-ledger.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

/** The newest year in which the row has a value (a row of the ledger has at least one). */
const newestYear = (r: Row, years: string[]): string => [...years].reverse().find((y) => r.values[y] !== null && r.values[y] !== undefined) ?? years[years.length - 1];

function LedgerTable({ ledger, picked, onPick }: { ledger: Ledger; picked: Pick | null; onPick: (pick: Pick) => void }) {
  const years = ledgerYears(ledger);
  const [questions, setQuestions] = useState<Map<string, string>>(new Map());
  // a transition-plan indicator's field name is its id: Results shows its question, and so does the ledger
  useEffect(() => {
    let live = true;
    api.getTransitionPlanIndicators().then((l) => { if (live) setQuestions(new Map(l.map((i) => [i.identifier, i.question]))); }, () => {});
    return () => { live = false; };
  }, []);
  const rows = [...ledger.rows].sort((a, b) => Number(questions.has(a.field)) - Number(questions.has(b.field))); // the figures first
  return (
    <section className="argus-ledger-values" aria-labelledby="ledger-values">
      <h2 id="ledger-values">Approved values over time</h2>
      <p>Only approved values. The newest run wins; open means no approved value yet.</p>
      {ledger.rows.length === 0 ? (
        <p className="muted">No value of this company has been approved yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table" aria-labelledby="ledger-values">
            <thead>
              <tr>
                <th scope="col">Field</th>
                {years.map((y) => <th key={y} scope="col" className="num">{y}</th>)}
                <th scope="col" className="num">Change</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.field_id} aria-selected={picked !== null && r.field_id === picked.fieldId}>
                  <td className="argus-ledger-field">
                    <button type="button" className="link-button" title={questions.get(r.field) ?? r.field} onClick={() => onPick({ fieldId: r.field_id, year: newestYear(r, years) })}>
                      {questions.get(r.field) ? <>{questions.get(r.field)} <span className="mono muted">{r.field}</span></> : r.field}
                    </button>
                  </td>
                  {years.map((y) => {
                    const open = r.values[y] === null || r.values[y] === undefined;
                    return (
                      <td key={y} className={open ? "num await-text" : "num mono"}>
                        {open ? cellText(r.values[y]) : (
                          <button type="button" className="argus-ledger-cell" aria-label={`${r.field} ${y}`} aria-current={picked !== null && picked.fieldId === r.field_id && picked.year === y ? "true" : undefined} onClick={() => onPick({ fieldId: r.field_id, year: y })}>{cellText(r.values[y])}</button>
                        )}
                      </td>
                    );
                  })}
                  <td className="num mono">{changeText(r.change)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** The latest ratified version of every rating that covers this company, each linking to its verdict. */
function LedgerRatings({ ledger }: { ledger: Ledger }) {
  const [ratings, setRatings] = useState<CompanyRating[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ref = issuerRef(ledger);

  useEffect(() => {
    let live = true;
    setRatings(null);
    setError(null);
    api.getRatingsByCompany(ref).then(
      (r) => { if (live) setRatings(r); },
      (err) => { if (live) setError(errorDetail(err as Error)); },
    );
    return () => { live = false; };
  }, [ref]);

  return (
    <section className="argus-ledger-card argus-ledger-ratings" aria-labelledby="ledger-ratings">
      <h2 id="ledger-ratings">Ratings</h2>
      {error && <p className="error-text" role="alert">The ratings could not be loaded: {error}.</p>}
      {!error && !ratings && <p className="muted" role="status">Loading…</p>}
      {ratings && ratings.length === 0 && <p className="muted">No ratified rating covers this company yet.</p>}
      {ratings && ratings.length > 0 && (
        <ul>
          {ratings.map((r) => (
            <li key={r.rating_id}>
              <a href={verdictHref(r, ref)} aria-label={`${r.name} v${r.version}, letter ${r.letter}, score ${r.score}`}>
                <b className="argus-ledger-letter" aria-hidden="true">{r.letter}</b>
                <span className="argus-ledger-rating-name">{r.name} <span className="muted mono">v{r.version}</span></span>
                <span className="mono">{r.score}</span>
                {r.provisional && <span className="muted mono">provisional</span>}
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** One field over the years, as the layout draws it: a line with a dot per year that has a number. Shown in the panel's head. */
function LedgerChart({ row, years }: { row: Row; years: string[] }) {
  const pts = series(row, years);
  if (!pts) return null;
  const [W, H, PAD] = [366, 110, 20];
  const lo = Math.min(...pts.map((p) => p.value));
  const hi = Math.max(...pts.map((p) => p.value));
  const x = (y: string) => PAD + (years.length === 1 ? 0 : (years.indexOf(y) / (years.length - 1)) * (W - 2 * PAD));
  const y = (v: number) => 20 + (hi === lo ? 0.5 : 1 - (v - lo) / (hi - lo)) * 55;
  return (
    <svg className="argus-ledger-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={pts.map((p) => `${p.year}: ${cellText(p.value)}`).join(", ")}>
      <g className="grid">{[20, 55, 90].map((v) => <path key={v} d={`M0 ${v}H${W}`} />)}</g>
      <path className="line" d={pts.map((p, i) => `${i ? "L" : "M"}${x(p.year)} ${y(p.value)}`).join(" ")} />
      {pts.map((p) => <circle key={p.year} cx={x(p.year)} cy={y(p.value)} r="4" />)}
      {years.map((yr) => <text key={yr} x={Math.min(x(yr) - 14, W - 30)} y={H - 4}>{yr}</text>)}
    </svg>
  );
}

/** The value of a ledger cell as the source answer reads it: `12.5 Mt CO2e`. */
const valueText = (s: LedgerSource) => [cellText(s.value), typeof s.value === "boolean" ? null : s.unit].filter(Boolean).join(" "); // a yes/no has no unit

/** The cited page of the picked value, the same pane Review shows. */
function LedgerSourceTab({ source, error }: { source: LedgerSource | null; error: string | null }) {
  if (error) return <p className="error-text ctx-empty" role="alert">The source could not be loaded: {error}.</p>;
  if (!source) return <p className="muted ctx-empty" role="status">Loading…</p>;
  return <SourcePane lines={source.evidence.map((e) => ({ page: e.page, chunk: null, score: null, evidence: e }))} fullHref={null} />;
}

/** Publishes the picked value to the context panel: its head (name, value, chart), its source page and its model calls.
 * Nothing picked: the company's name, and the Ask tab only. */
function useLedgerSelection(ledger: Ledger | null, picked: Pick | null) {
  const [read, setRead] = useState<{ key: string; source: LedgerSource | null; error: string | null } | null>(null);
  const key = ledger && picked ? `${ledger.company_id}/${picked.fieldId}/${picked.year}` : null;
  useEffect(() => {
    if (!ledger || !picked) return;
    let live = true;
    const at = `${ledger.company_id}/${picked.fieldId}/${picked.year}`;
    api.getLedgerSource(ledger.company_id, picked.fieldId, picked.year).then(
      (source) => { if (live) setRead({ key: at, source, error: null }); },
      (err) => { if (live) setRead({ key: at, source: null, error: errorDetail(err as Error) }); },
    );
    return () => { live = false; };
  }, [ledger, picked]);
  const answer = read?.key === key ? read : null;

  const selection = useMemo<PanelSelection | null>(() => {
    if (!ledger) return null;
    const row = picked && ledger.rows.find((r) => r.field_id === picked.fieldId);
    if (!picked || !row) return { title: ledger.name, tabs: {} };
    const source = answer?.source ?? null;
    return {
      title: `${row.field} · ${picked.year}`,
      detail: source ? valueText(source) : undefined,
      chart: <LedgerChart row={row} years={ledgerYears(ledger)} />,
      tabs: {
        source: <LedgerSourceTab source={source} error={answer?.error ?? null} />,
        trace: source ? <ValueTrace runId={source.run_id} companyId={ledger.company_id} fieldId={picked.fieldId} /> : <p className="muted ctx-empty" role="status">Loading…</p>,
      },
    };
  }, [ledger, picked, answer]);
  useContextSelection(selection);
}

/** One row per run that holds an approved value of the company, each opening that run's review. */
function LedgerRuns({ ledger }: { ledger: Ledger }) {
  if (ledger.runs.length === 0) return <p className="argus-ledger-empty">No run holds an approved value of this company.</p>;
  return (
    <ul className="argus-ledger-runs" aria-label={`Runs with ${ledger.name}`}>
      {ledger.runs.map((r) => (
        <li key={r.run_id}>
          <a href={`#/argus/review/${encodeURIComponent(r.run_id)}`}>
            <span className="mono">{r.run_id}</span>
            <span>{r.label}</span>
            <span className="mono">{r.date}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

/** Approved values, Runs and Last run, as the ledger serves them. */
function LedgerKpis({ ledger }: { ledger: Ledger }) {
  const cells = [["Approved values", String(ledger.rows.length)], ["Runs", String(ledger.runs.length)], ["Last run", ledger.runs[0]?.date ?? "—"]];
  return (
    <div className="argus-ledger-kpis">
      {cells.map(([name, value]) => (
        <div key={name}>
          <span>{name}</span>
          <strong>{value}</strong>
        </div>
      ))}
    </div>
  );
}

/** #/argus/ledger[/<company>]: one company's approved values by year across all Argus runs. Reads only. */
export function ArgusLedger({ companyId }: { companyId: string | null }) {
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Pick | null>(null);
  const [startError, setStartError] = useState<string | null>(null);
  const [tab, setTab] = useState<"values" | "runs">("values");
  const me = useMe();
  const canEdit = !!me && me.role !== "viewer";
  useLedgerSelection(ledger, picked);

  useEffect(() => {
    setPicked(null);
    setTab("values");
    setLedger(null);
    setError(null);
    if (!companyId) return;
    let live = true;
    api.getArgusLedger(companyId).then(
      (l) => { if (live) setLedger(l); },
      (err) => { if (live) setError(errorDetail(err as Error)); },
    );
    return () => { live = false; };
  }, [companyId]);

  const startExtraction = () => {
    if (!ledger) return;
    const { name, ticker, isin, lei, cik } = ledger;
    openNewFlow({ company: { name, ticker: ticker ?? undefined, isin: isin ?? undefined, lei: lei ?? undefined, cik: cik ?? undefined }, firstScreen: "settings" })
      .catch((err) => setStartError(errorDetail(err as Error)));
  };

  return (
    <div className="page hub argus-ledger">
      <header className="wk-head">
        <div className="wk-head-crumb">
          Company ledger {ledger && <><span>/</span> <span>{ledger.name}</span></>}
          <CompanySwitch />
          <a className="button-link" href={ledger?.isin ? `#/companies/${encodeURIComponent(`ISIN:${ledger.isin}`)}` : "#/companies"}>
            {ledger?.isin ? "All company data" : "All companies"}
          </a>
        </div>
        <div className="argus-ledger-title">
          <div>
            <h1>{ledger?.name ?? "Company ledger"}</h1>
            {ledger && <p className="mono argus-ledger-meta">{metaLine(ledger)}</p>}
          </div>
          {ledger && (
            <div className="argus-ledger-actions">
              <button type="button" className="secondary" onClick={() => download(ledger)}>Download CSV</button>
              {canEdit && <button type="button" onClick={startExtraction}>New extraction for {ledger.name}</button>}
            </div>
          )}
        </div>
      </header>
      {!companyId && (
        <>
          <p className="help-text">One year of extracted values across companies. Pick a company above for its history.</p>
          <LedgerGridView />
        </>
      )}
      {error && <p className="error-text" role="alert">The ledger could not be loaded: {error}.</p>}
      {startError && <p className="error-text" role="alert">The extraction could not be started: {startError}.</p>}
      {companyId && !ledger && !error && <p className="muted" role="status">Loading…</p>}
      {ledger && (
        <>
          <LedgerKpis ledger={ledger} />
          <LedgerRatings ledger={ledger} />
          <div className="argus-ledger-tabs" role="tablist" aria-label="Ledger sections">
            {(["values", "runs"] as const).map((t) => (
              <button key={t} type="button" role="tab" id={`ledger-tab-${t}`} aria-controls="ledger-tabpanel" aria-selected={tab === t} onClick={() => setTab(t)}>{t === "values" ? "Values" : "Runs"}</button>
            ))}
          </div>
          <div role="tabpanel" id="ledger-tabpanel" aria-labelledby={`ledger-tab-${tab}`}>
          {tab === "runs" ? <LedgerRuns ledger={ledger} /> : (
            <LedgerTable ledger={ledger} picked={picked} onPick={setPicked} />
          )}
          </div>
        </>
      )}
    </div>
  );
}
