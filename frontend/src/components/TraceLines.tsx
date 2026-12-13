import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { STAGE_LABEL, type CallSummary } from "../lib/runTrace";

const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour12: false });

/** One call per line, newest last: the local time, the stage, the model, the seconds and the cost, each in its own span
 * (spec context-panel). A call with an error ends with `failed`. */
function TraceLines({ calls }: { calls: CallSummary[] }) {
  if (calls.length === 0) return <p className="muted ctx-empty">No model calls yet.</p>;
  return (
    <ol className="ctx-trace">
      {[...calls].sort((a, b) => a.created_at.localeCompare(b.created_at)).map((c) => (
        <li key={c.call_id}>
          <span className="mono">{time(c.created_at)}</span>{" "}
          <span>{STAGE_LABEL[c.stage] ?? c.stage}</span>{" "}
          <span className="mono">{c.model}</span>{" "}
          <span className="mono">{c.seconds.toFixed(1)} s</span>{" "}
          <span className="mono">{c.cost_usd === null ? "—" : `$${c.cost_usd.toFixed(2)}`}</span>
          {c.error && <>{" "}<span className="error-text">failed</span></>}
        </li>
      ))}
    </ol>
  );
}

/** The model calls that produced one value of a run: the panel's Trace tab. */
export function ValueTrace({ runId, companyId, fieldId }: { runId: string; companyId: string; fieldId: string }) {
  const calls = useQuery({ queryKey: ["run", "calls", runId, companyId, fieldId], queryFn: () => api.getRunCalls(runId, { company_id: companyId, field_id: fieldId }) });
  if (calls.isError) return <p className="error-text ctx-empty" role="alert">The model calls could not be loaded.</p>;
  if (!calls.data) return <p className="muted ctx-empty" role="status">Loading…</p>;
  return <TraceLines calls={calls.data} />;
}
