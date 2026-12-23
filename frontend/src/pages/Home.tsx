import { LineIcon } from "../components/LineIcon";
import { useRuns } from "../lib/hubData";
import type { InboxKind } from "../lib/inbox";
import { useMe } from "../lib/reviewer";
import { useInboxCount } from "../lib/useInbox";
import { WORKSPACES } from "../lib/processes";
import { useRunProgress } from "../lib/runList";
import { runTitle, stepBar, workspaceOf } from "../lib/runningNow";
import { RAIL_WORKSPACES, WORKSPACE_ICON } from "../lib/workbench";
import type { RunManifest } from "../types";
import "../styles/inbox.css";

const go = (href: string) => () => { window.location.hash = href.slice(1); };

function RunningRow({ run }: { run: RunManifest }) {
  const progress = useRunProgress(run);
  const title = runTitle(run);
  const done = Math.round((100 * (run.completed_count + run.failed_count)) / Math.max(run.company_count, 1));
  return (
    <tr data-href={title.href} onClick={go(title.href)}>
      <td><a href={title.href}>{title.text}</a></td>
      <td>{done} %</td>
      <td>{stepBar(run, progress.data).text}</td>
    </tr>
  );
}

// The Needs your decision table: the kinds in the order they are listed, and the workspace that decides each.
const DECISION_KINDS: [InboxKind, where: string][] = [
  ["Fields", "Argus View"], ["Classification", "Theme Lab"], ["Action", "Data Hub"],
  ["Runs", "Runs"], ["Stewardship", "StewardIQ"], ["Document", "Argus View"],
];

const greeting = (hour: number) => (hour >= 5 && hour < 12 ? "Good morning" : hour >= 12 && hour < 18 ? "Good afternoon" : "Good evening");

/** `#/home`: the greeting, what waits for a decision by kind, the five workspaces, each with how many runs it has going, and the runs that are going. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const running = (runs ?? []).filter((r) => r.status === "running");
  const { byKind, loaded, failed } = useInboxCount();
  const waiting = DECISION_KINDS.filter(([kind]) => byKind[kind] > 0);
  // The loopback dev sign-in is called "dev"; "Good morning, dev" says nothing.
  const name = useMe()?.name?.trim() ?? "";

  return (
    <div className="home">
      <header className="page-bar"><h1>{greeting(new Date().getHours())}{name && name !== "dev" ? `, ${name}` : ""}</h1></header>

      <h2>Needs your decision {waiting.length > 0 && <span className="count">{waiting.length}</span>}</h2>
      {waiting.length > 0 ? (
        <div className="home-scroll">
          <table className="home-table home-decisions">
            <thead><tr><th>Kind</th><th>Waiting</th><th>Where</th></tr></thead>
            <tbody>
              {waiting.map(([kind, where]) => {
                const href = `#/inbox?kind=${kind}`;
                return (
                  <tr key={kind}>
                    <td><a href={href}><LineIcon name="Waiting" size={16} /> {kind}</a></td>
                    <td><a href={href}>{byKind[kind]}</a></td>
                    <td><a href={href}>{where}</a></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className={failed || loaded ? "home-none" : "home-none loading"}>{failed ? "Decisions could not be loaded." : loaded ? "Nothing waits for you." : "Loading…"}</p>
      )}

      <h2>Workspaces</h2>
      <div className="ws-links">
        {RAIL_WORKSPACES.map((id) => {
          const w = WORKSPACES.find((x) => x.id === id)!;
          const going = running.filter((r) => workspaceOf(r)?.id === id).length;
          return (
            <a key={id} className="ws-link" href={`#/${id}`}>
              <LineIcon name={WORKSPACE_ICON[id]} size={24} />
              <span className="ws-link-name">{w.name}</span>
              <span className="ws-link-purpose">{w.purpose}</span>
              {going > 0 && <span className="ws-link-running">{going} running</span>}
            </a>
          );
        })}
      </div>

      <h2>Running now {running.length > 0 && <span>{running.length}</span>}</h2>
      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. {runs ? "Showing the last answer." : "Counts are unknown until the backend responds."}{" "}
          <button className="link-button" onClick={retry}>Retry</button>
        </p>
      )}
      {running.length > 0 ? (
        <div className="home-scroll">
          <table className="home-table">
            <thead><tr><th>Run</th><th>Progress</th><th>Now</th></tr></thead>
            <tbody>{running.map((r) => <RunningRow key={r.run_id} run={r} />)}</tbody>
          </table>
        </div>
      ) : (
        !error && <p className={runs === null ? "home-none loading" : "home-none"}>{runs === null ? "Loading…" : "Nothing running."}</p>
      )}
    </div>
  );
}
