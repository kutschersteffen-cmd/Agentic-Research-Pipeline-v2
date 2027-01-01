import { apiMessage } from "../lib/apiError";
import { useQuery } from "@tanstack/react-query";
import { LoadFailed, RowsLoading } from "../components/inbox/States";
import { LineIcon } from "../components/LineIcon";
import { portfoliosQuery } from "../features/data_hub/portfolios/queries";
import { useRuns } from "../lib/hubData";
import { dueText, inboxQuery, openText, type InboxTask } from "../lib/inbox";
import { useMe } from "../lib/reviewer";
import { WORKSPACES } from "../lib/processes";
import { runHref, runName, runProgress, runsToday, workspaceOf, workspaceState } from "../lib/runningNow";
import { RAIL_WORKSPACES, WORKSPACE_ICON, workspaceHref } from "../lib/workbench";
import { clock } from "../lib/runs";
import { QuietRun } from "../components/QuietRun";
import type { RunManifest } from "../types";
import "../styles/inbox.css";
import { taskIcon } from "../lib/icons";
import { Icon } from "../components/Icon";
import { GAP } from "../lib/gap";

const TASKS_SHOWN = 5;
const FIRST_STEPS = [
  { title: "Load your holdings", text: "ARP then knows which companies matter to you.", action: "Open Feeds", href: "#/feeds" },
  { title: "Read your first reports", text: "Pick a schema and a few companies. Start with ten.", action: "Start a run", href: "#/argus" },
  { title: "Define a theme", text: "Describe it in one sentence. ARP proposes the companies.", action: "New theme", href: "#/rdLab" },
];

const go = (href: string) => () => { window.location.hash = href.slice(1); };
const greeting = (hour: number) => (hour >= 5 && hour < 12 ? "Good morning" : hour >= 12 && hour < 18 ? "Good afternoon" : "Good evening");

function Tasks({ tasks }: { tasks: InboxTask[] }) {
  const due = tasks.slice(0, TASKS_SHOWN).some((t) => t.due);
  return (
    <table className="home-table home-tasks">
      <thead><tr><th>Task</th><th>Workspace</th><th>Open</th>{due && <th>Due</th>}</tr></thead>
      <tbody>
        {tasks.slice(0, TASKS_SHOWN).map((t) => {
          const href = `#/inbox?task=${encodeURIComponent(t.id)}`;
          return (
            <tr key={t.id} data-href={href} onClick={go(href)}>
              <td><span className="ibx-task"><Icon name={taskIcon(t.id)} /><span><a href={href}>{t.title}</a><small>{t.about && <span>{t.about}{GAP}</span>}{t.why}</small></span></span></td><td>{t.workspace}</td><td>{openText(t)}</td>{due && <td className="ibx-due">{dueText(t.due)}</td>}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function RunRow({ run }: { run: RunManifest }) {
  const href = runHref(run);
  const going = run.status === "running";
  const { percent, text } = runProgress(run);
  return (
    <tr data-href={href} onClick={go(href)}>
      <td>{going ? <a href={href}>{runName(run)}</a> : <b>{runName(run)}</b>}</td>
      <td>{workspaceOf(run)?.name ?? "Agent ARP"}</td>
      <td>{going ? <span className="home-progress"><i aria-hidden="true"><i style={{ width: `${percent}%` }} /></i><span>{text}<QuietRun run={run} /></span></span> : <span className="ibx-status" data-tone="good">Finished {clock(run.updated_at)}</span>}</td>
      <td>{!going && <a href={href}>Open result</a>}</td>
    </tr>
  );
}

function Workspaces({ tasks, runs }: { tasks: InboxTask[]; runs: RunManifest[] }) {
  return (
    <div className="ws-links">
      {RAIL_WORKSPACES.map((id) => {
        const w = WORKSPACES.find((x) => x.id === id)!;
        const { waiting, running } = workspaceState(id, tasks, runs);
        return (
          <a key={id} className="ws-link" data-box="card" href={workspaceHref(id)}>
            <LineIcon name={WORKSPACE_ICON[id]} size={24} />
            <span className="ws-link-name">{w.name}</span>
            <span className="ws-link-purpose">{w.purpose}</span>
            <span className="ws-link-state">
              {waiting > 0 && <span className="ws-link-waiting">{waiting} waiting</span>}
              {running > 0 && <span className="ws-link-running">{running} running</span>}
            </span>
          </a>
        );
      })}
    </div>
  );
}

/** `#/home`: what needs a decision, the five workspaces, and the runs of today. On the first day, before there is a run, a task or a
 * portfolio, three steps to start with. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const inbox = useQuery(inboxQuery);
  const tasks = inbox.data?.you ?? [];
  const nothingYet = runs?.length === 0 && inbox.data !== undefined && tasks.length === 0;
  const portfolios = useQuery({ ...portfoliosQuery, enabled: nothingYet });
  const firstDay = nothingYet && portfolios.data?.length === 0;
  const unsure = nothingYet && portfolios.isPending; // nobody sees the page of a normal day first
  // The loopback dev sign-in is called "dev"; "Good morning, dev" says nothing.
  const name = useMe()?.name?.trim() ?? "";
  const today = runsToday(runs ?? []);

  function decisions() {
    if (inbox.data && !unsure) return tasks.length > 0 ? <Tasks tasks={tasks} /> : <p className="home-none">Nothing waits for you.</p>;
    if (inbox.isError) return <LoadFailed title="The decisions could not be loaded" text="The rest of ARP still works." onRetry={() => void inbox.refetch()} />;
    return <RowsLoading rows={TASKS_SHOWN} />;
  }

  return (
    <div className="home">
      <header className="page-bar"><h1>{firstDay ? "Welcome" : greeting(new Date().getHours())}{name && name !== "dev" ? `, ${name}` : ""}</h1></header>
      {firstDay ? (
        <>
          <h2>Start here</h2>
          <ol className="home-start">
            {FIRST_STEPS.map((s, i) => <li key={s.title}><div><b>{s.title}</b><p>{s.text}</p></div><a className={i === 0 ? "ibx-link ibx-primary" : "ibx-link"} href={s.href}>{s.action}</a></li>)}
          </ol>
        </>
      ) : (
        <>
          <div className="home-head">
            <h2>Needs your decision {tasks.length > 0 && <span className="count">{tasks.length}</span>}</h2>
            {tasks.length > TASKS_SHOWN && <a href="#/inbox">All {tasks.length.toLocaleString("en-US")} in the Inbox</a>}
          </div>
          {decisions()}
        </>
      )}

      <h2>Workspaces</h2>
      <Workspaces tasks={tasks} runs={runs ?? []} />

      {!firstDay && (
        <>
          <h2>Runs today</h2>
          {error && <LoadFailed title="Runs could not be loaded" text={apiMessage(error)} onRetry={() => void retry()} />}
          {today.length > 0 && (
            <div className="scroll-box home-runs">
              <table className="home-table">
                <thead><tr><th>Run</th><th>Workspace</th><th>Progress</th><th><span className="visually-hidden">Result</span></th></tr></thead>
                <tbody>{today.map((r) => <RunRow key={r.run_id} run={r} />)}</tbody>
              </table>
            </div>
          )}
          {!error && runs === null && <RowsLoading rows={2} />}
          {runs !== null && today.length === 0 && <p className="home-none">No runs today.</p>}
        </>
      )}
    </div>
  );
}
