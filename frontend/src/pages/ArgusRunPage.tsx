import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { FileLink } from "../components/FileLink";
import { SourcePanel } from "../components/SourcePanel";
import { citationSource } from "../lib/citationSource";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import { useOpenPanel } from "../lib/useOpenPanel";
import { valueLabel } from "../lib/fieldValue";
import { queryKeys } from "../lib/queryClient";
import { STAGES, STAGE_LABEL, companyStatus, isActive, timeText, type CallSummary, type CompanyProgress } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { allResults } from "./argusResultsData";
import { POLL_MS } from "../lib/useArgusRun";
import type { ExtractedField, ExtractionRecord } from "../types";

const hasValue = (f: ExtractedField | undefined) => !!f && f.value !== null && f.value !== undefined;
type Filter = "review" | "missing" | "running";
const FILTERS: [Filter, string][] = [["review", "Needs review"], ["missing", "Not found"], ["running", "Running"]];

/** Where a company without a stored result stands: the stage it is in (with its field count), failed, or queued. */
function stageText(c: CompanyProgress): string {
  const failed = STAGES.find((s) => c.stages[s]?.status === "failed");
  if (failed) return `Failed in ${STAGE_LABEL[failed]}`;
  const now = STAGES.filter((s) => c.stages[s]?.status === "running").pop();
  if (!now) return companyStatus(c) === "completed" ? "Saving" : "Queued";
  const { done_fields: done, total_fields: total } = c.stages[now];
  return total ? `${STAGE_LABEL[now]} · ${done} of ${total} fields` : STAGE_LABEL[now];
}

/** How a value is stored, one line per attribute it has, in the order a reader checks them. */
function storedLines(f: ExtractedField): [string, string][] {
  const lines: [string, unknown][] = [
    ["Value", hasValue(f) ? valueLabel(f) : null], ["State", f.value_state], ["Why not found", f.not_found_reason],
    ["As written", f.raw_value_text], ["Unit", f.unit], ["Normalised", f.canonical_value != null ? `${f.canonical_value} ${f.canonical_unit ?? ""}`.trim() : null],
    ["Period", f.period_start || f.period_end ? `${f.period_start ?? ""} to ${f.period_end ?? ""}` : null], ["Basis", f.basis],
    ["Qualifiers", f.qualifiers?.join(", ")], ["Scale applied", f.scale_applied], ["FX", f.fx_rate_ref ?? f.fx_rate],
    ["Confidence", f.confidence.toFixed(2)], ["Extractor", f.extractor_confidence?.toFixed(2)], ["Verifier", f.verifier_confidence?.toFixed(2)],
    ["Grounded in the source", f.grounded ? "yes" : "no"], ["Sources disagree", f.conflicting_sources ? "yes" : null],
    ["Route", f.route], ["Review reasons", f.review_reasons?.join("; ")],
    ["Checks failed", f.checks?.filter((c) => c.outcome === "fail").map((c) => `${c.check_id}: ${c.detail}`).join("; ")],
    ["Verifier notes", f.verifier_notes], ["Field id", f.field_id],
  ];
  return lines.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => [k, String(v)]);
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
      {source ? <SourcePanel source={source} onClose={onClose} inPanel /> : <p className="muted">No source document is cited for this value.</p>}
    </div>
  );
}

/** `#/argus/run/<run>`: one run, the values it has found of the companies × fields it covers (spec research-workbench, slice 5). The
 * panel's `Log` tab holds its model calls; a value opens its page in the `Source` tab. */
export function ArgusRunPage({ runId }: { runId: string }) {
  const manifest = useQuery(runListQuery).data?.find((r) => r.run_id === runId);
  const live = isActive(manifest);
  const results = useQuery({ queryKey: ["run", runId, "results"], queryFn: () => allResults(runId), refetchInterval: live ? POLL_MS : false });
  const progress = useQuery({ queryKey: queryKeys.runProgress(runId), queryFn: () => api.getRunProgress(runId), refetchInterval: live ? POLL_MS : false });
  const [filters, setFilters] = useState<Set<Filter>>(new Set());
  // undefined: nothing clicked yet, so the first cited value shows (Steffen 2026-12-15: the results page always shows the source); null: closed
  const [picked, setPicked] = useState<{ company: string; field: string } | null | undefined>(undefined);
  const showPanel = useShowPanel();
  const queryClient = useQueryClient();
  const [stopping, setStopping] = useState(false);
  const [stopError, setStopError] = useState("");
  async function stop() {
    setStopping(true);
    setStopError("");
    try {
      await api.cancelRun(runId);
      await queryClient.invalidateQueries({ queryKey: queryKeys.allRuns }); // the button goes with the status
    } catch (e) {
      setStopError((e as Error).message);
    } finally {
      setStopping(false);
    }
  }

  // One pass over the results: the records with fields, the field columns, each company's best cell per field, and what is done.
  const grid = useMemo(() => {
    const records = (results.data ?? []).filter((r) => Array.isArray(r.fields));
    const names = new Map<string, string>();
    const cells = new Map<string, Map<string, ExtractedField>>();
    for (const r of records) {
      const row = new Map<string, ExtractedField>();
      for (const f of r.fields) {
        if (!names.has(f.field_id)) names.set(f.field_id, f.field_name);
        const have = row.get(f.field_id);
        if (!have || (!hasValue(have) && hasValue(f))) row.set(f.field_id, f);
      }
      cells.set(r.company_id, row);
    }
    const fields = [...names];
    const found = (r: ExtractionRecord, id: string) => hasValue(cells.get(r.company_id)?.get(id));
    return {
      records, fields, cells,
      total: records.length * fields.length,
      done: records.reduce((n, r) => n + fields.filter(([id]) => found(r, id)).length, 0),
      found,
    };
  }, [results.data]);
  const { records, fields, total, done, found } = grid;
  const cell = (r: ExtractionRecord, fieldId: string): ExtractedField | undefined => grid.cells.get(r.company_id)?.get(fieldId);
  const running = new Set((progress.data?.companies ?? []).filter((c) => companyStatus(c) === "running").map((c) => c.company_id));
  // A company's values are stored when all its stages are done, so until then its row shows the stage it is in.
  const pending = (progress.data?.companies ?? []).filter((c) => !records.some((r) => r.company_id === c.company_id));
  const planned = total + pending.length * fields.length;
  const percent = planned ? Math.floor((100 * done) / planned) : 0;
  const shown = records.filter((r) => filters.size === 0
    || (filters.has("review") && r.needs_review)
    || (filters.has("missing") && fields.some(([id]) => !found(r, id)))
    || (filters.has("running") && running.has(r.company_id)));
  const toggle = (f: Filter) => setFilters((s) => { const next = new Set(s); if (!next.delete(f)) next.add(f); return next; });

  const firstCited = picked === undefined ? records.flatMap((r) => r.fields.filter((f) => f.citations.length > 0).map((f) => ({ company: r.company_id, field: f.field_id })))[0] : undefined;
  const at = picked ?? firstCited;
  const pickedRecord = at ? records.find((r) => r.company_id === at.company) : undefined;
  const pickedField = pickedRecord && at ? cell(pickedRecord, at.field) : undefined;
  useOpenPanel(!!pickedField, undefined, true); // from 1101 px the value and its document open with the first cited value, below it on a click; no tab, so an open Ask stays open
  const selection = useMemo<PanelSelection>(() => {
    const log = { id: "log", label: "Log", content: <RunLog runId={runId} live={live} names={new Map((progress.data?.companies ?? []).map((c) => [c.company_id, c.name]))} fieldNames={new Map(fields)} /> };
    return {
      title: pickedField ? pickedField.field_name : runId,
      detail: pickedField ? pickedRecord?.name : "Model calls",
      tabs: {},
      panes: pickedField ? [{ id: "value", label: "Value", content: <ValueDetails field={pickedField} company={pickedRecord?.name ?? ""} onClose={() => setPicked(null)} /> }, log] : [log],
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, live, pickedField, progress.data, fields]);
  useContextSelection(selection);

  return (
    <section className="scr run-page">
      <ScreenHead screen="Argus View" crumbs={<span className="mono scr-run">{runId}</span>}>
        <a className="button-link secondary" href={`#/argus/inspector/${encodeURIComponent(runId)}`}>Walkthrough and inspector</a>
        <FileLink className="button-link secondary" url={api.auditPackageRunUrl(runId)} name={`audit-run-${runId}.zip`}>Download audit package</FileLink>
        {(manifest?.status === "completed" || manifest?.status === "partially_completed") && <a className="button-link secondary" href={`#/argus/run-review/${encodeURIComponent(runId)}`}>Run review</a>}
        <FileLink className="button-link secondary" url={api.exportRunCsvUrl(runId)} name={`${runId}.csv`}>Export</FileLink>
        {manifest?.status === "running" && <button type="button" className="secondary" disabled={stopping} onClick={() => void stop()}>Stop run</button>}
      </ScreenHead>
      {stopError && <p className="error-text" role="alert">The run could not be stopped: {stopError}.</p>}
      {results.isError && <p className="error-text" role="alert">The results could not be loaded: {results.error.message}.</p>}
      {results.isPending && <p className="muted" role="status">Loading…</p>}
      {results.isSuccess && (
        <>
          <h2 className="run-progress">
            {fields.length ? <>{done} of {planned} values <span className="mono">{percent}%</span></>
              : `${pending.length} ${pending.length === 1 ? "company" : "companies"} in progress`}
          </h2>
          <div role="group" aria-label="Show" className="show-chips">
            {FILTERS.map(([id, label]) => <button key={id} type="button" aria-pressed={filters.has(id)} onClick={() => toggle(id)}>{label}</button>)}
          </div>
          <div className="wb-scroll" role="region" aria-label="Results" tabIndex={0}>
            <table className="plain-table run-grid">
              <thead>
                <tr><th scope="col">Company</th>{fields.map(([id, name]) => <th key={id} scope="col">{name}</th>)}</tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.company_id}>
                    <th scope="row">{r.name}</th>
                    {fields.map(([id]) => {
                      const f = cell(r, id);
                      return (
                        <td key={id}>
                          {f ? (
                            <button type="button" className="link-button run-cell" aria-label={`${r.name}, ${f.field_name}`} aria-pressed={at?.company === r.company_id && at.field === id} onClick={() => { setPicked({ company: r.company_id, field: id }); showPanel(); }}>
                              {hasValue(f) ? valueLabel(f) : "—"}
                            </button>
                          ) : "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {(filters.size === 0 || filters.has("running")) && pending.filter((c) => filters.size === 0 || running.has(c.company_id)).map((c) => (
                  <tr key={c.company_id} className="run-pending">
                    <th scope="row">{c.name} <small className="muted">{stageText(c)}</small></th>
                    {fields.map(([id]) => <td key={id} className="muted">…</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
            {records.length === 0 && pending.length === 0 && <p className="scr-empty">No values yet.</p>}
          </div>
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
  if (!calls.data) return <p className="muted ctx-empty" role="status">Loading…</p>;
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
      {rows.length === 0 && <p className="muted ctx-empty">No model calls{needle ? " match" : " yet"}.</p>}
    </div>
  );
}
