import { useContext, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { DotStepper, type DotStep } from "../components/workbench/DotStepper";
import { allResults } from "./argusResultsData";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { reviewHref } from "../lib/argusFlow";
import { queryKeys } from "../lib/queryClient";
import { GLYPH, STAGES, STAGE_LABEL, isActive } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { POLL_MS } from "../lib/useArgusRun";
import { ARGUS_RUN_TYPES, label } from "../lib/argusStart";

const SHOWN = 300;

/** `#/argus/inspector[/<run>[/<company>[/<field>]]]`: the stages each company went through, and the run's model calls in order (spec
 * research-workbench, slice 5). A call opens its prompt and answer in the panel's `Step` tab. Without a run it lists the runs. */
export function ArgusInspector({ runId, companyId, fieldId }: { runId: string | null; companyId: string | null; fieldId: string | null }) {
  const runs = useQuery(runListQuery);
  if (!runId) {
    const extraction = (runs.data ?? []).filter((r) => ARGUS_RUN_TYPES.includes(r.run_type));
    return (
      <section className="scr">
        <ScreenHead screen="Argus View" crumbs="Inspector" />
        {runs.isSuccess && extraction.length === 0 && <p className="scr-empty">No extraction runs yet <a href="#/argus/new">Start extraction</a></p>}
        <ul className="wb-plain">
          {extraction.map((r) => <li key={r.run_id}><a href={`#/argus/inspector/${encodeURIComponent(r.run_id)}`}><span className="mono">{r.run_id}</span> · {label(r)}</a></li>)}
        </ul>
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
  const results = useQuery({ queryKey: ["run", runId, "results"], queryFn: () => allResults(runId), refetchInterval: every }); // the field names (shared with the run page)
  const fieldNames = new Map((results.data ?? []).flatMap((r) => (Array.isArray(r.fields) ? r.fields : []).map((f) => [f.field_id, f.field_name] as const)));
  const showPanel = useContext(PanelShowContext);
  const [picked, setPicked] = useState<number | null>(null);
  const [all, setAll] = useState(false);
  const names = new Map((progress.data?.companies ?? []).map((c) => [c.company_id, c.name]));

  const ordered = useMemo(
    () => (calls.data ?? []) // the API lists them in call order
      .filter((c) => (!companyId || c.company_id === companyId) && (!fieldId || c.field_id === fieldId)),
    [calls.data, companyId, fieldId],
  );
  const visible = all ? ordered : ordered.slice(0, SHOWN);
  const at = visible.findIndex((c) => c.call_id === picked);
  const steps: DotStep[] = visible.map((c, i) => ({
    label: [STAGE_LABEL[c.stage] ?? c.stage, names.get(c.company_id) ?? c.company_id, c.field_id && (fieldNames.get(c.field_id) ?? c.field_id)].filter(Boolean).join(" · "),
    state: at < 0 ? "done" : i < at ? "done" : i === at ? "now" : "wait",
    onSelect: () => { setPicked(c.call_id); showPanel("step"); }, // the panel may be closed
  }));

  const selection = useMemo<PanelSelection | null>(() => picked === null ? null : {
    title: "Model call",
    detail: `${runId} · call ${picked}`,
    tabs: {},
    panes: [{ id: "step", label: "Step", content: <StepDetail callId={picked} /> }],
  }, [picked, runId]);
  useContextSelection(selection);

  return (
    <section className="scr">
      <ScreenHead screen="Argus View" crumbs={<><span className="mono scr-run">{runId}</span> <span className="scr-sep">/</span> Inspector</>}>
        <a className="button-link secondary" href={`#/argus/run/${encodeURIComponent(runId)}`}>Run</a>
        <a className="button-link secondary" href={reviewHref(runId)}>Open in review</a>
      </ScreenHead>
      <h2>Inspector</h2>
      {progress.isError && <p className="muted" role="status">The stages of this run are not available.</p>}
      <div className="wb-scroll" role="region" aria-label="Stages per company" tabIndex={0}>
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
      <h2>Walkthrough</h2>
      {companyId && <p className="muted">Only the calls of {names.get(companyId) ?? companyId}{fieldId ? `, ${fieldId}` : ""}. <a href={`#/argus/inspector/${encodeURIComponent(runId)}`}>Show every call</a></p>}
      {calls.isError && <p className="error-text" role="alert">The model calls could not be loaded.</p>}
      {calls.isSuccess && ordered.length === 0 && <p className="scr-empty">No model calls for this run yet.</p>}
      <DotStepper steps={steps} />
      {!all && ordered.length > SHOWN && <p><button type="button" className="secondary" onClick={() => setAll(true)}>Show all {ordered.length} calls</button></p>}
    </section>
  );
}

/** The panel's `Step` tab: the call's system text, prompt and answer exactly as the run recorded them. */
function StepDetail({ callId }: { callId: number }) {
  const detail = useQuery({ queryKey: ["model-call", callId], queryFn: () => api.getModelCall(callId), staleTime: Infinity });
  if (detail.isError) return <p className="error-text ctx-empty" role="alert">Could not load this call.</p>;
  const d = detail.data;
  if (!d) return <p className="muted ctx-empty" role="status">Loading…</p>;
  if (d.redacted) return <p className="muted ctx-empty">Hidden for your role</p>;
  return (
    <div className="step-detail">
      <p className="mono">{[d.model, d.seconds != null && `${d.seconds.toFixed(1)} s`, d.input_tokens != null && `${d.input_tokens} in`, d.output_tokens != null && `${d.output_tokens} out`].filter(Boolean).join(" · ")}</p>
      {d.system && <><h3>System</h3><pre>{d.system}</pre></>}
      <h3>Prompt</h3>
      <pre>{d.prompt}</pre>
      <h3>Answer</h3>
      <pre>{typeof d.answer === "string" ? d.answer : JSON.stringify(d.answer, null, 2)}</pre>
    </div>
  );
}
