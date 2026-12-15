import "../styles/workbenchOverview.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { DecisionPanel } from "../components/DecisionPanel";
import { KeyFigures } from "../components/workbench/KeyFigures";
import { useRuns } from "../lib/hubData";
import { WORKSPACES, stepHref, type Process, type WorkspaceId } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { canResumeRun, dayMonth, runTypeLabel } from "../lib/runs";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { useResume } from "../lib/useResume";
import type { Activity as StepActivity } from "../lib/workspaceCard";
import { itemsOf, oldestFirst, percentDone, workspaceActivity, workspaceKpis } from "../lib/workspacePage";
import type { RunManifest, StewardshipFlow } from "../types";
import { RunProcess, stepView, useActivity, useHouseFlow, writeWalk } from "./ProcessHub";

/** The overview of Design Studio and Data Hub (spec research-workbench, slice 9): one dense page. Key figures, what needs a decision,
 * what runs, then each process as a table of its steps. No frames: titles, content and hairlines. */
export function WorkbenchOverview({ id }: { id: Extract<WorkspaceId, "transitionIntel" | "dataHub"> }) {
  const w = WORKSPACES.find((x) => x.id === id)!;
  const { runs, error, retry } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  const itemsQuery = useQuery(reviewItemsQuery);
  const all = itemsQuery.data ?? [];
  const items = oldestFirst(itemsOf(w, all), runs ?? []);
  const kpis = runs ? workspaceKpis(w, runs, all, new Date()) : null;
  const running = runs ? workspaceActivity(w, runs) : null;
  return (
    <div className="page scr-page scr-flat wb-overview">
      <header className="wbo-title">
        <h1>{w.name}</h1>
        <p className="scr-lead">{w.purpose}</p>
      </header>
      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. Step states are unknown until the backend responds.{" "}
          <button type="button" className="link-button" onClick={retry}>Retry</button>
        </p>
      )}
      {kpis && <KeyFigures figures={kpis.map((k) => ({ label: k.label, value: k.value }))} />}
      <Decisions items={items} />
      {running && <RunsNow {...running} onResumed={retry} />}
      {w.processes.map((p) => (
        <Steps key={p.id} p={p} runs={runs} flow={flow} activity={activity} />
      ))}
    </div>
  );
}

/** The first three review items of the workspace, each decided in place. */
function Decisions({ items }: { items: ReturnType<typeof oldestFirst> }) {
  const queryClient = useQueryClient();
  if (items.length === 0) return null;
  const decided = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
    void queryClient.invalidateQueries({ queryKey: queryKeys.waiting });
  };
  return (
    <section aria-labelledby="wbo-decisions">
      <h2 id="wbo-decisions">Needs your decision</h2>
      {items.slice(0, 3).map((i) => <DecisionPanel key={`${i.run_id}/${i.item_key}`} item={i} onDecided={decided} />)}
      <p className="wbo-count">Showing {Math.min(3, items.length)} of {items.length}</p>
    </section>
  );
}

/** Runs that run or failed in this workspace: the type, how far it is as text, and Resume for a failed one. */
function RunsNow({ running, failed, onResumed }: ReturnType<typeof workspaceActivity> & { onResumed: () => void }) {
  const { busyId, error, resume } = useResume();
  if (running.length + failed.length === 0) return null;
  return (
    <section aria-labelledby="wbo-running">
      <h2 id="wbo-running">Running now</h2>
      <table className="data-table stack-on-phone">
        <thead><tr><th>Run</th><th>State</th><th aria-label="Action" /></tr></thead>
        <tbody>
          {running.map((r) => (
            <tr key={r.run_id}><td><a href={`#/history/${encodeURIComponent(r.run_id)}`}>{runTypeLabel(r.run_type)}</a></td><td>{progress(r)}</td><td /></tr>
          ))}
          {failed.slice(0, 3).map((r) => (
            <tr key={r.run_id}>
              <td><a href={`#/history/${encodeURIComponent(r.run_id)}`}>{runTypeLabel(r.run_type)}</a></td>
              <td className="wbo-failed">Failed · {dayMonth(r.created_at)}</td>
              <td>{canResumeRun(r.run_type, r.status) && <button type="button" className="secondary" disabled={busyId !== null} onClick={() => void resume(r.run_id, onResumed)}>Resume</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="error-text" role="alert">{error.message}</p>}
    </section>
  );
}

const progress = (r: RunManifest): string => {
  const p = percentDone(r);
  return p === null ? "Running" : `Running · ${p} %`;
};

/** One process: its title and cadence, the Run button where it has one, and its steps as rows: step, what it does, where it stands. */
function Steps({ p, runs, flow, activity }: { p: Process; runs: RunManifest[] | null; flow: StewardshipFlow | null; activity: StepActivity | null }) {
  return (
    <section aria-labelledby={`wbo-${p.id}`}>
      <div className="wbo-head">
        <h2 id={`wbo-${p.id}`}>{p.title}</h2>
        <span className="chip">{p.cadence}</span>
        {p.run && <RunProcess p={p} compact />}
      </div>
      <p className="wbo-done"><strong>Done when</strong> {p.outcome}</p>
      <table className="data-table stack-on-phone">
        <thead><tr><th>Step</th><th>What it does</th><th>State</th></tr></thead>
        <tbody>
          {p.steps.map((s, i) => {
            const view = stepView(s, runs, flow, activity);
            return (
              <tr key={`${s.tab}-${s.sub ?? ""}-${i}`}>
                <td>{s.planned ? s.label : <a href={stepHref(s)} onClick={() => writeWalk({ id: p.id, step: i })}>{s.label}</a>}</td>
                <td>{s.does}</td>
                <td className={s.planned ? "wbo-planned" : `wbo-${view.line.tone}`}>{s.planned ? "Planned" : view.line.text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
