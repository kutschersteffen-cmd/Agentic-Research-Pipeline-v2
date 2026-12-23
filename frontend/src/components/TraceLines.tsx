import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { POLL_MS } from "../lib/useArgusRun";
import { STAGE_LABEL, type CallSummary } from "../lib/runTrace";

const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour12: false });

/** One call per line, newest last: the local time, the stage, the model, the seconds and the cost, each in its own span
 * (spec context-panel). A call with an error ends with `failed`. */
function TraceLines({ calls, last, live = false }: { calls: CallSummary[]; last?: number; live?: boolean }) {
  if (calls.length === 0) return <p className="muted ctx-empty">No model calls yet.</p>;
  const sorted = [...calls].sort((a, b) => a.created_at.localeCompare(b.created_at)).slice(last ? -last : 0);
  return (
    <ol className="ctx-trace">
      {sorted.map((c, i) => (
        <li key={c.call_id} className={live && i === sorted.length - 1 ? "ctx-trace-live" : undefined}>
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

/** The model calls of a run, narrowed to a company and a field when given: the panel's Trace tab. `last` keeps the newest n;
 * `live` polls every `POLL_MS` and marks the newest line as the one the agent is on. */
export function CallTrace({ runId, companyId, fieldId, last, live = false }: { runId: string; companyId?: string; fieldId?: string; last?: number; live?: boolean }) {
  const calls = useQuery({
    queryKey: ["run", runId, "calls", companyId, fieldId],
    queryFn: () => api.getRunCalls(runId, { company_id: companyId, field_id: fieldId }),
    refetchInterval: live ? POLL_MS : false,
  });
  if (calls.isError) return <p className="error-text ctx-empty" role="alert">The model calls could not be loaded.</p>;
  if (!calls.data) return <p className="muted ctx-empty loading" role="status">Loading…</p>;
  return <TraceLines calls={calls.data} last={last} live={live} />;
}

/** The model calls that produced one value of a run. */
export const ValueTrace = ({ runId, companyId, fieldId }: { runId: string; companyId: string; fieldId: string }) => <CallTrace runId={runId} companyId={companyId} fieldId={fieldId} />;
