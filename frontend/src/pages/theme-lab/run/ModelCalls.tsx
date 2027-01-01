import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { StepDetail } from "../../../components/StepDetail";
import { timeText, STAGE_LABEL } from "../../../lib/runTrace";
import { Failure, Loading, Section, SidePanel, usePick } from "../../theme-builder/parts";
import type { RunView } from "../../theme-builder/themeApi";
import { GAP } from "../../../lib/gap";

const POLL_MS = 3000;
const stageName = (s: string) => (STAGE_LABEL as Record<string, string>)[s] ?? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");

/** Every model call of the run: who it was for, which stage, which model, how many tokens and how long. A click opens the prompt and the answer, as in Argus. */
export function ModelCalls({ run, live, onClose }: { run: RunView; live: boolean; onClose: () => void }) {
  const calls = useQuery({ queryKey: ["theme-builder", "run-calls", run.run_id], queryFn: () => api.getRunCalls(run.run_id), refetchInterval: live ? POLL_MS : false });
  const { picked, pick, close } = usePick<number>();
  const names = new Map(run.rows.map((r) => [r.company_id, r.name]));
  const rows = [...(calls.data ?? [])].sort((a, b) => (a.created_at ?? "").localeCompare(b.created_at ?? ""));
  const open = rows.find((c) => c.call_id === picked);
  return (
    <Section title="Model calls" actions={<button type="button" className="secondary" onClick={onClose}>Close</button>}>
      <Failure of={calls.error} />
      {calls.isPending ? <Loading /> : rows.length === 0 ? <p className="muted">No model calls{live ? " yet" : " in this run; answers reused from an earlier run need none"}.</p> : (
        <div className="tb-table-wrap" data-long={rows.length > 10}>
          <table className="tb-table phone-rows" aria-label="Model calls">
            <thead><tr><th>Company</th><th>Stage</th><th>Model</th><th>Tokens</th><th>Time</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.call_id} aria-selected={picked === c.call_id} onClick={() => pick(c.call_id)} className="tl-call">
                  <td><button type="button" className="link" aria-label={`Open the call for ${names.get(c.company_id) ?? c.company_id}, ${stageName(c.stage)}`} onClick={() => pick(c.call_id)}>{names.get(c.company_id) ?? c.company_id}</button></td>
                  <td data-label="Stage">{stageName(c.stage)}</td>
                  <td data-label="Model">{c.model}</td>
                  <td data-label="Tokens" className="mono">{c.input_tokens} in{GAP}{c.output_tokens} out{c.error && <span className="error-text"> failed</span>}</td>
                  <td data-label="Time" className="mono">{c.seconds.toFixed(1)} s{GAP}{timeText(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && <SidePanel title={`${names.get(open.company_id) ?? open.company_id}: ${stageName(open.stage)}`} onClose={close}><StepDetail callId={open.call_id} /></SidePanel>}
    </Section>
  );
}
