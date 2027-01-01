import { RowsLoading } from "../components/ui/RowsLoading";
import { fieldTitle } from "../lib/fieldNames";
import { useContext, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { RunGone } from "../components/argus/RunGone";
import { RunName } from "../components/argus/RunName";
import { ScreenHead } from "../components/argus/ScreenHead";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { reviewHref } from "../lib/argusFlow";
import { queryKeys } from "../lib/queryClient";
import { GLYPH, STAGES, STAGE_LABEL, isActive } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { POLL_MS } from "../lib/useArgusRun";
import { ARGUS_RUN_TYPES, label } from "../lib/argusStart";
import { isRunGone } from "../lib/apiError";
import { activatable } from "../lib/activatable";
import { when } from "../lib/runs";
import { StatusPill } from "../components/StatusPill";
import { Icon } from "../components/Icon";
import { StepDetail } from "../components/StepDetail";
import { LoadError } from "../components/LoadError";
import { Fold } from "../components/workbench/Fold";
import { KeyFigures } from "../components/workbench/KeyFigures";
import { Select } from "../components/ui/Select";
import { GAP } from "../lib/gap";

const SHOWN = 300;
type RoleFilter = "all" | "extractor" | "verifier" | "adjudicator" | "errors";
/** What each role does, as the screen says it. */
const STEP_WORD: Record<string, string> = { extractor: "Reads values", verifier: "Checks values", adjudicator: "Decides" };
const SWITCH_UP_TO = 6; // up to this many companies they are chips, more are a list
const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1e3 ? `${Math.round(n / 1e3)} k` : String(n));

/** `#/argus/inspector[/<run>[/<company>[/<field>]]]`: the stages each company went through, and the run's model calls
 * with role filters, token/cost telemetry, retries/fallbacks, and prompt/answer/chunks inspection in the right panel. */
export function ArgusInspector({ runId, companyId, fieldId }: { runId: string | null; companyId: string | null; fieldId: string | null }) {
  const runs = useQuery(runListQuery);
  if (!runId) {
    const extraction = (runs.data ?? []).filter((r) => ARGUS_RUN_TYPES.includes(r.run_type));
    return (
      <section className="scr">
        <ScreenHead title="Inspector" />
        {runs.isError && <LoadError what="Runs" error={runs.error} />}
        {runs.isPending && <RowsLoading rows={8} what="Loading the runs…" compact />}
        {runs.isSuccess && extraction.length === 0 && <p className="scr-empty">No extraction runs yet <a href="#/argus/new">Start extraction</a></p>}
        {extraction.length > 0 && <p className="muted">Pick a run to see what each step read, asked and answered.</p>}
        {extraction.length > 0 && (
          <div className="wb-scroll wb-fixed" role="region" aria-label="Runs" tabIndex={0}>
            <table className="plain-table">
              <thead><tr><th scope="col">Study</th><th scope="col">Status</th><th scope="col" className="r">Companies</th><th scope="col">Created</th><th scope="col">Run ID</th></tr></thead>
              <tbody>
                {extraction.map((r) => (
                  <tr key={r.run_id} {...activatable(() => { window.location.hash = `#/argus/inspector/${encodeURIComponent(r.run_id)}`; })}>
                    <td><a href={`#/argus/inspector/${encodeURIComponent(r.run_id)}`}>{label(r)}</a></td>
                    <td><StatusPill status={r.status} /></td>
                    <td className="mono r">{r.company_count}</td>
                    <td className="mono">{when(r.created_at)}</td>
                    <td className="mono">{r.run_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    );
  }
  return <InspectorRun runId={runId} companyId={companyId} fieldId={fieldId} />;
}

function InspectorRun({ runId, companyId, fieldId }: { runId: string; companyId: string | null; fieldId: string | null }) {
  const live = isActive(useQuery(runListQuery).data?.find((r) => r.run_id === runId));
  const every = live ? POLL_MS : false;
  const progress = useQuery({ queryKey: queryKeys.runProgress(runId), queryFn: () => api.getRunProgress(runId), refetchInterval: every });
  const calls = useQuery({ queryKey: ["run", runId, "calls"], queryFn: () => api.getRunCalls(runId), refetchInterval: every });
  // The field names only: they come with any one row (from the run's schema), so a live run is not read in full every few seconds.
  // The run's field names: its schema, known before the first row is stored (the run page reads the same summary).
  const summary = useQuery({ queryKey: ["run", runId, "results-summary"], queryFn: () => api.getExtractionResultsSummary(runId), staleTime: Infinity });
  const fieldNames = new Map(Object.entries(summary.data?.field_names ?? {}).map(([id, name]) => [id, fieldTitle(name)]));
  const showPanel = useContext(PanelShowContext);
  const [picked, setPicked] = useState<number | null>(null);
  const [roleFilter, setRoleFilter] = useState<RoleFilter>("all");
  const [all, setAll] = useState(false);
  const companies = progress.data?.companies ?? [];
  const names = new Map(companies.map((c) => [c.company_id, c.name]));
  const goCompany = (id: string) => { window.location.hash = `#/argus/inspector/${encodeURIComponent(runId)}${id ? `/${encodeURIComponent(id)}` : ""}`; };

  const scoped = useMemo(
    () => (calls.data ?? [])
      .filter((c) => (!companyId || c.company_id === companyId) && (!fieldId || c.field_id === fieldId)),
    [calls.data, companyId, fieldId],
  );
  const ordered = useMemo(() => {
    if (roleFilter === "all") return scoped;
    if (roleFilter === "errors") return scoped.filter((c) => Boolean(c.error) || (c.retry_no ?? 0) > 0 || Boolean(c.fallback_from));
    return scoped.filter((c) => (c.role ?? "").toLowerCase().includes(roleFilter));
  }, [scoped, roleFilter]);

  const visible = all ? ordered : ordered.slice(0, SHOWN);
  const pickedCall = ordered.find((c) => c.call_id === picked) ?? null;

  const pickedTitle = pickedCall ? STEP_WORD[(pickedCall.role ?? "").toLowerCase()] ?? STAGE_LABEL[pickedCall.stage] ?? pickedCall.stage : "Model call";
  const pickedWhere = pickedCall ? [names.get(pickedCall.company_id), pickedCall.field_id && (fieldNames.get(pickedCall.field_id) ?? pickedCall.field_id)].filter(Boolean).join(GAP) : "";
  const selection = useMemo<PanelSelection | null>(() => picked === null ? null : {
    title: pickedTitle,
    detail: `${pickedWhere ? `${pickedWhere}, ` : ""}call ${picked}${pickedCall?.attempt_no != null ? `, attempt ${pickedCall.attempt_no}` : ""}`,
    tabs: {},
    panes: [{ id: "step", label: "Step", content: <StepDetail callId={picked} /> }],
  }, [picked, pickedCall?.attempt_no, pickedTitle, pickedWhere]);
  const gone = isRunGone(progress.error);
  useContextSelection(gone ? null : selection);

  if (gone) return <section className="scr"><ScreenHead title="Inspector" /><RunGone /></section>;
  return (
    <section className="scr">
      <ScreenHead title="Inspector" what={<RunName runId={runId} />}>
        <a className="button-link secondary" href={`#/argus/run/${encodeURIComponent(runId)}`}><Icon name="Results" />Open results</a>
        <a className="button-link secondary" href={reviewHref(runId)}><Icon name="Review" />Open review</a>
      </ScreenHead>
      {calls.isSuccess && (
        <KeyFigures figures={[
          { label: "questions to a model", value: scoped.length.toLocaleString("en-US") },
          { label: "cost", value: `$${scoped.reduce((sum, c) => sum + (c.cost_usd ?? 0), 0).toFixed(2)}` },
          { label: "tokens", value: compact(scoped.reduce((sum, c) => sum + (c.input_tokens ?? 0) + (c.output_tokens ?? 0), 0)) },
          { label: "failed", value: scoped.filter((c) => c.error).length.toLocaleString("en-US") },
        ]} />
      )}
      {progress.isError && <p className="muted" role="status">The stages of this run are not available.</p>}
      <Fold title="Stages per company" summary="Where each company is in the run">
      <div className="wb-scroll ins-stages" role="region" aria-label="Stages per company" aria-busy={progress.isPending} tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Company</th>{STAGES.map((s) => <th key={s} scope="col">{STAGE_LABEL[s]}</th>)}</tr>
          </thead>
          <tbody>
            {(progress.data?.companies ?? []).map((c) => (
              <tr key={c.company_id} aria-selected={c.company_id === companyId}>
                <th scope="row"><a href={`#/argus/inspector/${encodeURIComponent(runId)}/${encodeURIComponent(c.company_id)}`}>{c.name}</a></th>
                {STAGES.map((s) => <td key={s}><span role="img" aria-label={`${STAGE_LABEL[s]}: ${c.stages[s]?.status ?? "not_reached"}`}>{GLYPH[c.stages[s]?.status ?? "not_reached"]}</span></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </Fold>

      {companyId && (fieldId || companies.length <= 1) && <p className="muted">Only the calls of {names.get(companyId) ?? companyId}{fieldId ? `, ${fieldNames.get(fieldId) ?? fieldId}` : ""}. <a href={`#/argus/inspector/${encodeURIComponent(runId)}`}>Show every call</a></p>}
      <div className="ins-tools">
        {scoped.some((c) => c.role || c.error) && (
          <div className="chips" role="group" aria-label="Filter model calls by step">
            {([
              ["all", "All"],
              ["extractor", STEP_WORD.extractor],
              ["verifier", STEP_WORD.verifier],
              ["adjudicator", STEP_WORD.adjudicator],
              ["errors", "Errors / Retries"],
            ] as [RoleFilter, string][]).map(([id, text]) => (
              <button key={id} type="button" aria-pressed={roleFilter === id} onClick={() => setRoleFilter(id)}>{text}</button>
            ))}
          </div>
        )}
        {companies.length > 1 && (companies.length <= SWITCH_UP_TO ? (
          <div className="chips" role="group" aria-label="Company">
            {[{ company_id: "", name: "All companies" }, ...companies].map((c) => (
              <button key={c.company_id} type="button" aria-pressed={(companyId ?? "") === c.company_id} onClick={() => goCompany(c.company_id)}>{c.name}</button>
            ))}
          </div>
        ) : (
          <label className="field-label inline-label">
            Company
            <Select value={companyId ?? ""} onChange={goCompany} options={[{ value: "", label: "All companies" }, ...companies.map((c) => ({ value: c.company_id, label: c.name }))]} />
          </label>
        ))}
      </div>
      {calls.isError && <LoadError what="The model calls" error={calls.error} />}
      {calls.isSuccess && ordered.length === 0 && (scoped.length > 0 && roleFilter !== "all" && roleFilter !== "errors"
        ? <p className="scr-empty">{roleFilter === "adjudicator" ? "The two readings agreed or went to review, so no model had to decide." : "No call of this step."}</p>
        : <><p className="scr-empty">No model calls for this run yet.</p><p className="muted">Answers reused from an earlier run need no new call.</p></>)}
      {visible.length > 0 && (
        <div className="wb-scroll" role="region" aria-label="Model calls" tabIndex={0}>
          <table className="plain-table ins-calls phone-rows">
            <thead>
              <tr>
                <th scope="col">Step</th>
                <th scope="col">Company</th>
                <th scope="col">Model</th>
                <th scope="col" className="num">Tokens read</th>
                <th scope="col" className="num">Tokens written</th>
                <th scope="col" className="num">Cost</th>
                <th scope="col" className="num">Time</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((c) => {
                const isSel = c.call_id === picked;
                const openCall = () => { setPicked(c.call_id); showPanel("step"); };
                const callLabel = STEP_WORD[(c.role ?? "").toLowerCase()] ?? STAGE_LABEL[c.stage] ?? c.stage;
                const field = c.field_id && (fieldNames.get(c.field_id) ?? c.field_id);
                return (
                  <tr
                    key={c.call_id}
                    aria-selected={isSel}
                    tabIndex={0}
                    onClick={openCall}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), openCall())}
                  >
                    <td data-name>
                      <button type="button" className="link-button" onClick={(e) => { e.stopPropagation(); openCall(); }}>{callLabel}</button>
                      {field && <span className="muted"> {field}</span>}
                    </td>
                    <td data-label="Company">{names.get(c.company_id) ?? c.company_id}</td>
                    <td className="mono" data-label="Model">{c.model ?? "—"}</td>
                    <td className="mono num" data-label="Tokens read" title={(c.cache_read_tokens ?? 0) > 0 ? `${c.cache_read_tokens} read from the cache` : undefined}>{c.input_tokens?.toLocaleString("en-US") ?? "—"}</td>
                    <td className="mono num" data-label="Tokens written">{c.output_tokens?.toLocaleString("en-US") ?? "—"}</td>
                    <td className="mono num" data-label="Cost">{c.cost_usd != null ? `$${c.cost_usd.toFixed(4)}` : "—"}</td>
                    <td className="mono num" data-label="Time">{c.seconds != null ? `${c.seconds.toFixed(1)}s` : "—"}</td>
                    <td className="mono" data-label="Status">
                      {c.error ? <span className="error-text">Failed</span>
                        : c.fallback_from ? `Fallback (${c.fallback_from})`
                          : (c.retry_no ?? 0) > 0 ? `Retry #${c.retry_no}`
                            : <span className="ins-done"><Icon name="Done" />Done</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!all && ordered.length > SHOWN && <p><button type="button" className="secondary" onClick={() => setAll(true)}>Show all {ordered.length} calls</button></p>}
    </section>
  );
}
