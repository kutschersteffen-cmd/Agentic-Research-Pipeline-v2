import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { costText, durationText, tokenText } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import {
  costOf, filtersFromSearch, searchOf, showingLine, statusOf, STATUS_WORD, worstStatus, type RunFilters,
} from "../lib/runWalkthrough";
import { pageLabel, scoreText, walkthroughHref } from "../lib/walkthrough";
import type { RunWalkthrough, Walkthrough } from "../types";

const STEPS: [string, string][] = [["read", "Read"], ["find", "Find passages"], ["extract", "Extract"], ["check", "Check"], ["combine", "Combine"]];
const PASSAGE_LINES = 12;
const COST_DELAY_MS = 300;

type Cell = RunWalkthrough["cells"][number];
const fieldKey = (c: Cell) => c.field_id ?? c.field ?? "";

/** The passages the value's walkthrough lists, one line each, the first twelve. */
function PanelPassages({ runId, company, item, periodEnd, href }: { runId: string; company: string; item: string; periodEnd: string | null; href: string }) {
  const [w, setW] = useState<Walkthrough | null | "failed">(null);
  useEffect(() => {
    let live = true;
    setW(null);
    api.getWalkthrough(runId, company, { item, period_end: periodEnd ?? "unspecified" }).then((r) => live && setW(r), () => live && setW("failed"));
    return () => {
      live = false;
    };
  }, [runId, company, item, periodEnd]);
  if (w === null) return <p className="muted" role="status">Loading passages…</p>;
  if (w === "failed") return <p className="muted">The passages could not be read.</p>;
  if (w.passages.length === 0) return <span className="muted">—</span>;
  const shown = w.passages.slice(0, PASSAGE_LINES);
  const rest = w.passages.length - shown.length;
  return (
    <>
      <ol className="wt-passages">
        {shown.map((p) => (
          <li key={p.rank} className="wt-line mono wt-scores">
            {[p.rank, pageLabel(p), p.doc_title ?? p.doc_id, scoreText(p.scores)].filter((x) => x !== "").join(" · ")}
          </li>
        ))}
      </ol>
      {rest > 0 && <a href={href}>and {rest} more</a>}
    </>
  );
}

/** Argus › Walkthrough › Whole run: what the run spent, and where, field by company. `search` holds the filters. */
export function ArgusRunWalkthrough({ runId, search = "" }: { runId: string; search?: string }) {
  const [filters, setFilters] = useState<RunFilters>(() => filtersFromSearch(search));
  const [minCost, setMinCost] = useState(filters.min_cost);
  const [w, setW] = useState<RunWalkthrough | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<{ field: string; company: string } | null>(null);
  useEffect(() => {
    let live = true; // an answer for older filter values than the current ones is dropped
    api.getRunWalkthrough(runId, filters).then((r) => live && (setW(r), setError("")), (e: Error) => live && setError(errorDetail(e)));
    return () => {
      live = false;
    };
  }, [runId, filters]);

  // A filter change writes the hash query in place: no new history entry, no remount.
  const latest = useRef(filters); // the timer below must not undo a select changed while it waited
  latest.current = filters;
  const apply = (change: Partial<RunFilters>) => {
    const now = latest.current;
    const next = { ...now, ...change };
    if (next.company === now.company && next.field === now.field && next.status === now.status && next.min_cost === now.min_cost) return;
    latest.current = next;
    setFilters(next);
    window.history.replaceState(window.history.state, "", `#/argus/walkthrough/${encodeURIComponent(runId)}${searchOf(next)}`);
  };
  useEffect(() => {
    const timer = setTimeout(() => apply({ min_cost: minCost.trim() }), COST_DELAY_MS);
    return () => clearTimeout(timer);
    // Only the typed value restarts the timer; apply reads the latest filters itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [minCost]);

  if (error && !w) return <p className="error-text" role="alert">{error}</p>;
  if (!w) return <p className="muted" role="status">Loading…</p>;

  const fields = [...new Set(w.cells.map(fieldKey))];
  const names = new Map(w.cells.map((c) => [fieldKey(c), c.field ?? c.field_id ?? ""]));
  const companies = [...new Map(w.cells.map((c) => [c.company_id ?? "", c.company ?? c.company_id ?? ""])).entries()];
  const at = (field: string, company: string) => w.cells.filter((c) => fieldKey(c) === field && c.company_id === company);
  const tiles: [string, string][] = [
    ["VALUES", String(w.values)], ["TIME", durationText(w.seconds)], ["TOKENS", tokenText(w.tokens)],
    ["COST", costText(w.cost_usd)], ["SECOND MODEL DISAGREED", String(w.disagreed)],
  ];
  const cells = picked ? at(picked.field, picked.company) : [];
  const stepSeconds = (key: string) => (key === "read" ? w.reads[picked!.company] ?? null : cells.reduce((n, c) => n + (c.steps[key] ?? 0), 0));
  const first = cells[0];
  const itemId = first && (first.field_id ?? picked!.field);
  const valueHref = first && walkthroughHref(runId, picked!.company, itemId, first.period_end);

  return (
    <section aria-label="Whole run">
      <div className="argus-run-tiles">
        {tiles.map(([label, value]) => (
          <div key={label} className="argus-run-tile"><span className="argus-kicker">{label}</span> <strong>{value}</strong></div>
        ))}
      </div>
      <div className="toolbar argus-run-filters" role="group" aria-label="Filter the values">
        <div>
          <label htmlFor="run-f-company">Company</label>
          <select id="run-f-company" value={filters.company} onChange={(e) => apply({ company: e.target.value })}>
            <option value="">All companies</option>
            {w.companies.map((c) => <option key={c.company_id ?? ""} value={c.company_id ?? ""}>{c.company ?? c.company_id}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="run-f-field">Field</label>
          <select id="run-f-field" value={filters.field} onChange={(e) => apply({ field: e.target.value })}>
            <option value="">All fields</option>
            {w.fields.map((f) => <option key={f.field_id ?? ""} value={f.field_id ?? ""}>{f.field ?? f.field_id}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="run-f-status">Status</label>
          <select id="run-f-status" value={filters.status} onChange={(e) => apply({ status: e.target.value })}>
            <option value="">Any status</option>
            {Object.entries(STATUS_WORD).map(([id, word]) => <option key={id} value={id}>{word}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="run-f-cost">Cost at least</label>
          <input id="run-f-cost" type="number" min="0" step="0.01" value={minCost} placeholder="USD"
            onChange={(e) => setMinCost(e.target.value)} onKeyDown={(e) => e.key === "Enter" && apply({ min_cost: minCost.trim() })} />
        </div>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="muted" aria-live="polite">{showingLine(w)}</p>
      {w.cells.length === 0 ? <p className="muted">No value matches these filters.</p> : (
        <div className="table-wrap">
          <table className="data-table argus-run-walk" aria-label="Seconds per value">
            <thead>
              <tr>
                <th scope="col">Field</th>
                {companies.map(([id, name]) => <th key={id} scope="col">{name}</th>)}
              </tr>
            </thead>
            <tbody>
              {fields.map((f) => (
                <tr key={f}>
                  <th scope="row">{names.get(f)}</th>
                  {companies.map(([id]) => {
                    const here = at(f, id);
                    const status = worstStatus(here);
                    return (
                      <td key={id}>
                        {here.length === 0 ? "—" : (
                          <>
                            <span className="run-dot" data-status={status} aria-hidden="true" />
                            <span className="visually-hidden">{STATUS_WORD[status]} </span>
                            <button type="button" className="link-button" aria-pressed={picked?.field === f && picked.company === id} onClick={() => setPicked({ field: f, company: id })}>
                              {durationText(here.reduce((n, c) => n + c.seconds, 0))}
                            </button>
                          </>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {picked && first && (
        <section className="card" aria-label="Steps of this value">
          <h2 className="argus-ask-head">{names.get(picked.field)} · {companies.find(([id]) => id === picked.company)?.[1]}</h2>
          <ol className="argus-run-steps">
            {STEPS.map(([key, label]) => {
              const s = stepSeconds(key);
              return <li key={key}><span>{label}</span> <strong>{s == null ? "—" : durationText(s)}</strong></li>;
            })}
          </ol>
          <dl className="argus-run-facts">
            <dt>Cost</dt><dd>{costOf(cells)}</dd>
            <dt>Status</dt><dd>{statusOf(cells)}</dd>
            <dt>Passages</dt>
            <dd><PanelPassages runId={runId} company={picked.company} item={itemId} periodEnd={first.period_end} href={valueHref} /></dd>
          </dl>
          <p className="row-actions">
            <a href={valueHref}>Open the value</a>
            <a href={valueHref}>Show the passage</a>
          </p>
        </section>
      )}
    </section>
  );
}
