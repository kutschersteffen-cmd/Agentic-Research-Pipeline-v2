import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { isTraced, logCompany, logLines, runTitle, stepBar } from "../lib/runningNow";
import { ACTIVE_STATUSES } from "../lib/runs";
import { AgentMark } from "./AgentMark";
import type { RunManifest } from "../types";

const SHOWN = 3;
const REFRESH_MS = 3000;

/** One running run: its title, step text, step bar and the last three log lines. Refreshes itself every 3 s. */
function RunningAgent({ run }: { run: RunManifest }) {
  const progress = useQuery({ queryKey: ["run", "progress", run.run_id], queryFn: () => api.getRunProgress(run.run_id), refetchInterval: REFRESH_MS });
  const company = isTraced(progress.data) ? logCompany(progress.data) : undefined;
  const calls = useQuery({
    queryKey: ["run", "calls", run.run_id, company?.company_id],
    queryFn: () => api.getRunCalls(run.run_id, { company_id: company!.company_id }),
    enabled: !!company,
    refetchInterval: REFRESH_MS,
  });
  const title = runTitle(run);
  const bar = stepBar(run, progress.data);
  const lines = company && calls.data ? logLines(calls.data, company.name || company.company_id) : [];
  return (
    <div className="running-agent">
      <div className="running-agent-head">
        <a href={title.href}><AgentMark size={24} working named />{title.text}</a>
        <span className={bar.failed ? "running-step-text failed" : "running-step-text"}>{bar.text}</span>
      </div>
      <div className="running-steps" aria-hidden="true">
        {bar.segments.map((s, i) => <span key={i} className={s} />)}
      </div>
      <ol className="running-log">
        {lines.length === 0 && <li>No log lines yet.</li>}
        {lines.map((l, i) => (
          <li key={i} className={i === lines.length - 1 ? "current" : undefined}>
            <time>{l.time}</time> {l.text}
          </li>
        ))}
      </ol>
    </div>
  );
}

/** The Home page's box of running agents (spec app-a1b-layout, slice 1): one column per running run, newest first, at most three. */
export function RunningNow({ runs }: { runs: RunManifest[] }) {
  const running = runs.filter((r) => ACTIVE_STATUSES.has(r.status)).sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  if (running.length === 0) return null;
  const more = running.length - SHOWN;
  return (
    <section className="running-now" aria-labelledby="running-now-title">
      <header>
        <span className="pulse" aria-hidden="true" />
        <h2 id="running-now-title">Running now</h2>
        <span className="running-count">{running.length} {running.length === 1 ? "agent" : "agents"}</span>
      </header>
      <div className="running-agents">
        {running.slice(0, SHOWN).map((r) => <RunningAgent key={r.run_id} run={r} />)}
      </div>
      {more > 0 && <a className="running-more" href="#/history">+{more} more running</a>}
    </section>
  );
}
