import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { MoreMenu } from "../components/argus/MoreMenu";
import { RunName } from "../components/argus/RunName";
import { ScreenHead } from "../components/argus/ScreenHead";
import { FactsByObject } from "../components/argus/FactsByObject";
import { FileLink } from "../components/FileLink";
import { SourcePanel } from "../components/SourcePanel";
import { citationSource } from "../lib/citationSource";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import { useOpenPanel } from "../lib/useOpenPanel";
import { useStopRun } from "../lib/useStopRun";
import { reviewHref } from "../lib/argusFlow";
import { fieldTitle } from "../lib/fieldNames";
import { useOpenValues } from "../lib/useOpenValues";
import { reasonSentence } from "../lib/routeReasons";
import { EXCLUDED_LABEL, codeText, failedChecks, fxSource, ruleNotes, valueLabel, writtenAmount } from "../lib/fieldValue";
import { queryKeys } from "../lib/queryClient";
import { STAGES, STAGE_LABEL, companyStatus, isActive, runEndLine, timeText, type CallSummary, type CompanyProgress } from "../lib/runTrace";
import { reviewSummaryQuery, runListQuery } from "../lib/sharedQueries";
import { POLL_MS } from "../lib/useArgusRun";
import type { ExtractedField, ExtractionRecord } from "../types";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

const hasValue = (f: ExtractedField | undefined) => !!f && f.value !== null && f.value !== undefined;
const EXCLUDED_WHY: Partial<Record<string, string>> = {
  all_excluded: "Every passage found has an excluded keyword of this field, so none was read",
  no_passage: "No passage in the reports matches this field",
  passages_silent: "The passages that were read do not give the value",
  some_excluded: "Passages with an excluded keyword of this field were not read, and the others do not give the value",
};
type Filter = "review" | "missing" | "running";
const FILTERS: [Filter, string][] = [["review", "Needs review"], ["missing", "Not found"], ["running", "Running"]];
const MANY_FIELDS = 8; // more columns than a screen shows get a search
/** Companies a page shows: a run page asks for these rows only, never the whole run. */
const PAGE_SIZE = 50;
/** What a reviewer's decision on a value is called next to it. */
const REVIEW_MARK: Record<string, string> = { approve: "approved", correct: "corrected", edit: "corrected", reject: "rejected" };
const SUMMARY_MS = 20_000;

/** Where a company without a stored result stands: the stage it is in (with its field count), failed, queued, or not read once the run was stopped. */
function stageText(c: CompanyProgress, stopped: boolean): string {
  const failed = STAGES.find((s) => c.stages[s]?.status === "failed");
  if (failed) return `Failed in ${STAGE_LABEL[failed]}`;
  const now = STAGES.filter((s) => c.stages[s]?.status === "running").pop();
  if (!now) return companyStatus(c) === "completed" ? "Saving" : stopped ? "Not read" : "Queued";
  const { done_fields: done, total_fields: total } = c.stages[now];
  return total ? `${STAGE_LABEL[now]} · ${done} of ${total} fields` : STAGE_LABEL[now];
}

/** How a value is stored, one line per attribute it has, in the order a reader checks them. */
function storedLines(f: ExtractedField): [string, string][] {
  const lines: [string, unknown][] = [
    ["Value", hasValue(f) ? valueLabel(f) : null], ["State", f.value_state && codeText(f.value_state)], ["Why not found", EXCLUDED_WHY[f.not_found_reason ?? ""] ?? f.not_found_reason],
    ["As written", f.raw_value_text ?? writtenAmount(f)], ["Unit", f.unit], ["Normalised", f.canonical_value != null ? `${f.canonical_value} ${f.canonical_unit ?? ""}`.trim() : null],
    ["Object", f.object_name], ["Period", f.period_start || f.period_end ? `${f.period_start ?? ""} to ${f.period_end ?? ""}` : null], ["Basis", f.basis],
    ["Qualifiers", f.qualifiers?.join(", ")], ["Scale applied", f.scale_applied], ["FX", fxSource(f)],
    ["Confidence", f.confidence.toFixed(2)], ["Extractor", f.extractor_confidence?.toFixed(2)], ["Verifier", f.verifier_confidence?.toFixed(2)],
    ["Grounded in the source", f.grounded ? "yes" : "no"], ["Sources disagree", f.conflicting_sources ? "yes" : null],
    ["Route", f.route], ["Review reasons", f.review_reasons?.map(reasonSentence).join(" ")],
    ["Checks failed", failedChecks(f).map((c) => `${c.check_id}: ${c.detail}`).join("; ")],
    ["Verifier notes", f.verifier_notes], ["Field id", f.field_id],
  ];
  return lines.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => [k, String(v)]);
}

interface Picked {
  company: string;
  field: string;
  fact: { basis?: string | null; period_end?: string | null }; // which of the field's rows: a company can have one per year or object
}

const isPicked = (at: Picked) => (f: ExtractedField) =>
  f.field_id === at.field && f.period_end === at.fact.period_end
  && (at.fact.basis === undefined || f.basis === at.fact.basis); // the page's slim rows carry the basis only for a fact about an object

/** The year of a value from before the newest period its field has: the cell says it, so nobody reads it as the current one. */
function olderYear(f: ExtractedField, fields: ExtractedField[]): string | null {
  const end = f.period_end;
  return end && hasValue(f) && fields.some((o) => o.field_id === f.field_id && (o.period_end ?? "") > end) ? end.slice(0, 4) : null;
}

/** The panel's `Value` tab: how the picked value is stored, then its source document at the cited page. */
function ValueDetails({ field, company, onClose }: { field: ExtractedField; company: string; onClose: () => void }) {
  const source = useMemo(() => citationSource(field.citations[0]), [field]);
  return (
    <div className="run-value">
      <p className="muted">{company}</p>
      <dl className="run-value-facts">
        {storedLines(field).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
      {ruleNotes(field).map((note) => <p key={note} className="muted">Note: {note}</p>)}
      {source ? <SourcePanel source={source} onClose={onClose} inPanel /> : <p className="muted">No source document is cited for this value.</p>}
    </div>
  );
}

/** `#/argus/run/<run>`: one run, the values it has found of the companies × fields it covers (spec research-workbench, slice 5). The
 * panel's `Log` tab holds its model calls; a value opens its page in the `Source` tab. */
export function ArgusRunPage({ runId }: { runId: string }) {
  const manifest = useQuery(runListQuery).data?.find((r) => r.run_id === runId);
  const live = isActive(manifest);
  const openCount = useOpenValues(runId);
  const openValues = openCount ?? 0;
  // The count reads every open value and can take seconds. The short summary says at once whether this run has any, so the review button's room is kept.
  const openRuns = useQuery(reviewSummaryQuery);
  const counting = openCount === undefined;
  const reviewComes = counting && !!openRuns.data?.value_runs?.includes(runId);
  const inspectorClass = counting && openRuns.isPending ? "button-link run-count-room" : openValues > 0 || reviewComes ? "button-link secondary" : "button-link";
  const progress = useQuery({ queryKey: queryKeys.runProgress(runId), queryFn: () => api.getRunProgress(runId), refetchInterval: live ? POLL_MS : false });
  const [filters, setFilters] = useState<Set<Filter>>(new Set());
  const [page, setPage] = useState(0);
  const [fieldSearch, setFieldSearch] = useState("");
  // undefined: nothing clicked yet, so the first cited value shows (Steffen 2026-12-15: the results page always shows the source); null: closed
  const [picked, setPicked] = useState<Picked | null | undefined>(undefined);
  const [openCompany, setOpenCompany] = useState<string | null>(null); // whose facts by object show below the grid
  const showPanel = useShowPanel();
  const queryClient = useQueryClient();
  const { stopping, error: stopError, stop } = useStopRun(manifest);

  const running = [...new Set((progress.data?.companies ?? []).filter((c) => companyStatus(c) === "running").map((c) => c.company_id))].sort();
  // The visible page only (the filters narrow the rows, ANDed); a live run refreshes that page, never the whole run.
  const narrow = { needs_review: filters.has("review"), missing: filters.has("missing"), company_id: filters.has("running") ? running : undefined };
  const noneRunning = filters.has("running") && running.length === 0;
  const results = useQuery({
    queryKey: ["run", runId, "results", page, narrow],
    queryFn: () => (noneRunning ? Promise.resolve({ total: 0, results: [] as ExtractionRecord[] }) : api.getExtractionResultsPage(runId, { offset: page * PAGE_SIZE, limit: PAGE_SIZE, slim: true, ...narrow })),
    refetchInterval: live ? POLL_MS : false,
    placeholderData: keepPreviousData,
  });
  // The run's totals are counted in SQL: when the page opens, and again whenever a company is stored or the run stops being live
  // (one at a time: a refresh asked while one is running joins it).
  // While the run is live a reload is asked at most every SUMMARY_MS (each costs seconds at thousands of companies); the last
  // company that finishes before the next one is due is counted by a trailing reload, and the end of the run reloads at once.
  const summaryAt = useRef(0);
  const summary = useQuery({
    queryKey: ["run", runId, "results-summary"],
    queryFn: () => { summaryAt.current = Date.now(); return api.getExtractionResultsSummary(runId); },
    staleTime: Infinity,
  });
  const finished = (progress.data?.companies ?? []).filter((c) => companyStatus(c) === "completed").length;
  useEffect(() => {
    const reload = () => { void queryClient.refetchQueries({ queryKey: ["run", runId, "results-summary"] }, { cancelRefetch: false }); };
    const wait = live ? SUMMARY_MS - (Date.now() - summaryAt.current) : 0;
    if (wait <= 0) { reload(); return undefined; }
    const timer = setTimeout(reload, wait);
    return () => clearTimeout(timer);
  }, [queryClient, runId, live, finished]);

  // The page's records with fields, the field columns (the run's, else the page's), each company's best cell per field.
  const grid = useMemo(() => {
    const records = (results.data?.results ?? []).filter((r) => Array.isArray(r.fields));
    const names = new Map<string, string>((summary.data?.fields ?? []).map((f) => [f.field_id, fieldTitle(f.field_name)]));
    const cells = new Map<string, Map<string, ExtractedField>>();
    for (const r of records) {
      const row = new Map<string, ExtractedField>();
      for (const f of r.fields) {
        if (!names.has(f.field_id)) names.set(f.field_id, fieldTitle(f.field_name));
        const have = row.get(f.field_id);
        if (!have || (!hasValue(have) && hasValue(f))) row.set(f.field_id, f);
      }
      cells.set(r.company_id, row);
    }
    return { records, fields: [...names], cells };
  }, [results.data, summary.data]);
  const { records, fields } = grid;
  const objectFields = summary.data?.object_fields ?? {};
  const allColumns = fields.filter(([id]) => !(id in objectFields));
  const wanted = fieldSearch.trim().toLowerCase();
  const columns = wanted ? allColumns.filter(([, name]) => name.toLowerCase().includes(wanted)) : allColumns;
  const hasObjects = (r: ExtractionRecord) => r.fields.some((f) => f.field_id in objectFields && f.value_state !== "not_applicable");
  const openRecord = records.find((r) => r.company_id === openCompany && hasObjects(r));
  const cell = (r: ExtractionRecord, fieldId: string): ExtractedField | undefined => grid.cells.get(r.company_id)?.get(fieldId);
  // A company's values are stored when all its stages are done, so until then its row shows the stage it is in (on the last page).
  const pending = (progress.data?.companies ?? []).filter((c) => companyStatus(c) !== "completed" && !records.some((r) => r.company_id === c.company_id));
  // Totals: the run's, from the summary; until it answers, the page's own.
  const runWide = summary.data && Array.isArray(summary.data.fields) && summary.data.fields.length > 0 ? summary.data : null;
  const companies = runWide ? runWide.companies : records.length;
  const total = Math.max(companies + pending.length, progress.data?.companies?.length ?? 0) * fields.length; // every company the run covers, stored or not
  const done = runWide ? runWide.fields.reduce((n, f) => n + f.found, 0) : records.reduce((n, r) => n + fields.filter(([id]) => hasValue(cell(r, id))).length, 0);
  const percent = total ? Math.floor((100 * done) / total) : 0;
  const matching = results.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(matching / PAGE_SIZE));
  const lastPage = page + 1 >= pages;
  const toggle = (f: Filter) => { setPage(0); setFilters((s) => { const next = new Set(s); if (!next.delete(f)) next.add(f); return next; }); };

  const firstCited = picked === undefined ? records.flatMap((r) => [...(grid.cells.get(r.company_id)?.values() ?? [])].filter((f) => f.citations.length > 0).map((f): Picked => ({ company: r.company_id, field: f.field_id, fact: f })))[0] : undefined;
  const at = picked ?? firstCited;
  const pickedRecord = at ? records.find((r) => r.company_id === at.company) : undefined;
  // The page's rows are slim (no quotes, checks or notes); the picked value's panel shows how it is stored, so that one company is read in full.
  const fullRecord = useQuery({
    queryKey: ["run", runId, "result", at?.company],
    queryFn: () => api.getExtractionResultsPage(runId, { limit: 1, company_id: [at?.company ?? ""] }),
    enabled: !!at,
    staleTime: Infinity, // a stored company's row does not change
    select: (d) => d.results[0],
  }).data;
  const pickedField = pickedRecord && at ? fullRecord?.fields.find(isPicked(at)) : undefined;
  useOpenPanel(!!pickedField, undefined, true); // from 1101 px the value and its document open with the first cited value, below it on a click; no tab, so an open Ask stays open
  const selection = useMemo<PanelSelection>(() => {
    const log = { id: "log", label: "Log", content: <RunLog runId={runId} live={live} names={new Map((progress.data?.companies ?? []).map((c) => [c.company_id, c.name]))} fieldNames={new Map(fields)} /> };
    return {
      title: pickedField ? fieldTitle(pickedField.field_name) : "Model calls",
      detail: pickedField ? pickedRecord?.name : undefined,
      tabs: {},
      panes: pickedField ? [{ id: "value", label: "Value", content: <ValueDetails field={pickedField} company={pickedRecord?.name ?? ""} onClose={() => setPicked(null)} /> }, log] : [log],
    };
  }, [runId, live, pickedField, pickedRecord, progress.data, fields]);
  useContextSelection(selection);

  return (
    <section className="scr run-page">
      <ScreenHead title="Results" what={<RunName runId={runId} />}>
        {(reviewComes || (counting && openRuns.isPending)) && <span className="button-link run-count-room" aria-hidden="true">Review 000 values</span>}
        {openValues > 0 && <a className="button-link" href={reviewHref(runId)}>Review {openValues.toLocaleString("en-US")} {openValues === 1 ? "value" : "values"}</a>}
        <a className={inspectorClass} href={`#/argus/inspector/${encodeURIComponent(runId)}`}>Continue to inspector</a>
        <MoreMenu>
          <FileLink url={api.auditPackageRunUrl(runId)} name={`audit-run-${runId}.zip`}>Download audit package</FileLink>
          {(manifest?.status === "completed" || manifest?.status === "partially_completed") && <a href={`#/argus/run-review/${encodeURIComponent(runId)}`}>Run review</a>}
          <FileLink url={api.exportRunCsvUrl(runId)} name={`${runId}.csv`}>Export values (CSV)</FileLink>
        </MoreMenu>
        {manifest?.status === "running" && <button type="button" className="secondary" disabled={stopping} aria-busy={stopping} onClick={() => void stop()}><Icon name="Stop" />Stop run</button>}
      </ScreenHead>
      {stopError && <p className="error-text" role="alert">The run could not be stopped: {stopError}.</p>}
      {manifest && runEndLine(manifest) && <p className="muted" role="status">{runEndLine(manifest)}</p>}
      {results.isError && <LoadError what="The results" error={results.error} />}
      {results.isPending && <p className="muted loading" role="status">Loading…</p>}
      {results.isSuccess && (
        <>
          <h2 className="run-progress">
            {fields.length ? <>{done.toLocaleString("en-US")} of {total.toLocaleString("en-US")} values <span className="mono">{percent}%</span></>
              : `${pending.length} ${pending.length === 1 ? "company" : "companies"} ${manifest?.status === "cancelled" ? "not read" : "in progress"}`}
          </h2>
          <div className="run-tools">
            <div role="group" aria-label="Show" className="chips">
              {FILTERS.map(([id, label]) => <button key={id} type="button" aria-pressed={filters.has(id)} onClick={() => toggle(id)}>{label}</button>)}
            </div>
            {allColumns.length > MANY_FIELDS && (
              <div className="list-search">
                <input type="search" aria-label="Find a field" placeholder="Find a field" value={fieldSearch} onChange={(e) => setFieldSearch(e.target.value)} />
                <span className="muted" role="status">{!wanted ? `${allColumns.length} fields, scroll sideways` : columns.length ? `${columns.length} of ${allColumns.length} fields` : "No field matches."}</span>
              </div>
            )}
          </div>
          {/* A half-hidden cell that gets the focus moves out from under the company; the browser alone leaves it there. */}
          <div className="wb-scroll" role="region" aria-label="Results" tabIndex={0} onFocus={(e) => e.target.matches(":focus-visible") && e.target.closest("td")?.scrollIntoView?.({ block: "nearest", inline: "nearest" })}>
            <table className="plain-table run-grid">
              <thead>
                <tr><th scope="col">Company</th>{columns.map(([id, name]) => <th key={id} scope="col">{name}</th>)}</tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.company_id}>
                    <th scope="row">
                      {hasObjects(r) ? (
                        <button type="button" className="link-button run-cell" aria-expanded={r === openRecord} onClick={() => setOpenCompany(r === openRecord ? null : r.company_id)}>{r.name}</button>
                      ) : r.name}
                    </th>
                    {columns.map(([id]) => {
                      const f = cell(r, id);
                      const year = f && olderYear(f, r.fields);
                      return (
                        <td key={id}>
                          {f ? (
                            <button type="button" className="link-button run-cell" aria-label={`${r.name}, ${fieldTitle(f.field_name)}`} aria-pressed={at?.company === r.company_id && at.field === id} onClick={() => { setPicked({ company: r.company_id, field: id, fact: f }); showPanel(); }}>
                              {hasValue(f) || EXCLUDED_LABEL[f.not_found_reason ?? ""] ? valueLabel(f) : "—"}{year && <small className="muted"> {year}</small>}{f.review_status ? <small className="muted"> {REVIEW_MARK[f.review_status] ?? f.review_status}</small> : f.route === "review" && <small className="muted"> in review</small>}
                            </button>
                          ) : "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {lastPage && (filters.size === 0 || filters.has("running")) && pending.filter((c) => filters.size === 0 || running.includes(c.company_id)).map((c) => (
                  <tr key={c.company_id} className="run-pending">
                    <th scope="row">{c.name} <small className="muted">{stageText(c, manifest?.status === "cancelled")}</small></th>
                    {columns.map(([id]) => <td key={id} className="muted">{manifest?.status === "cancelled" ? "—" : "…"}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
            {records.length === 0 && pending.length === 0 && <p className="scr-empty">{filters.size > 0 ? "No company matches." : "No values yet."}</p>}
          </div>
          {matching > PAGE_SIZE && (
            <nav className="run-pager" aria-label="Pages">
              <button type="button" className="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
              <span className="mono">{page * PAGE_SIZE + 1}–{Math.min(matching, (page + 1) * PAGE_SIZE)} of {matching} companies</span>
              <button type="button" className="secondary" disabled={lastPage} onClick={() => setPage(page + 1)}>Next</button>
            </nav>
          )}
          {openRecord && (
            <FactsByObject
              key={openRecord.company_id} record={openRecord} objectFields={objectFields}
              onSource={(f) => { setPicked({ company: openRecord.company_id, field: f.field_id, fact: f }); showPanel(); }}
              onDecided={() => queryClient.invalidateQueries({ queryKey: ["run", runId, "results"] })}
            />
          )}
        </>
      )}
    </section>
  );
}

/** The panel's `Log` tab: every model call of the run, newest last, narrowed by what is typed. */
function RunLog({ runId, live, names, fieldNames }: { runId: string; live: boolean; names: Map<string, string>; fieldNames: Map<string, string> }) {
  const [text, setText] = useState("");
  const calls = useQuery({ queryKey: ["run", runId, "calls"], queryFn: () => api.getRunCalls(runId), refetchInterval: live ? POLL_MS : false });
  if (calls.isError) return <p className="error-text ctx-empty" role="alert">The model calls could not be loaded.</p>;
  if (!calls.data) return <p className="muted ctx-empty loading" role="status">Loading…</p>;
  const line = (c: CallSummary) => [timeText(c.created_at), STAGE_LABEL[c.stage] ?? c.stage, names.get(c.company_id) ?? c.company_id, (c.field_id && fieldNames.get(c.field_id)) || c.field_id || "", c.model].filter(Boolean).join(" · ");
  const needle = text.trim().toLowerCase();
  const rows = [...calls.data].sort((a, b) => (a.created_at ?? "").localeCompare(b.created_at ?? "")).filter((c) => !needle || line(c).toLowerCase().includes(needle));
  return (
    <div className="run-log">
      <input type="search" aria-label="Filter calls" placeholder="Filter" value={text} onChange={(e) => setText(e.target.value)} />
      <ol className="ctx-trace">
        {rows.map((c) => (
          <li key={c.call_id}>
            {line(c)} <span className="mono">{c.seconds.toFixed(1)} s</span>{c.error && <span className="error-text"> failed</span>}
          </li>
        ))}
      </ol>
      {rows.length === 0 && <p className="muted ctx-empty">No model calls{needle ? " match" : live ? " yet" : " in this run; answers reused from an earlier run need none"}.</p>}
    </div>
  );
}
