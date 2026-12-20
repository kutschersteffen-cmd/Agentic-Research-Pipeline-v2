import { WorkspaceDrawing } from "../components/WorkspaceDrawing";
import { useRuns } from "../lib/hubData";
import { WORKSPACES } from "../lib/processes";
import { useRunProgress } from "../lib/runList";
import { runTitle, stepBar, workspaceOf } from "../lib/runningNow";
import { RAIL_WORKSPACES } from "../lib/workbench";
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

/** `#/home`: the five workspaces, each with how many runs it has going, and the runs that are going. What waits for a person is in the Inbox. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const running = (runs ?? []).filter((r) => r.status === "running");

  return (
    <div className="home">
      <h1>Home</h1>

      <div className="hubs">
        {RAIL_WORKSPACES.map((id) => {
          const w = WORKSPACES.find((x) => x.id === id)!;
          const going = running.filter((r) => workspaceOf(r)?.id === id).length;
          return (
            <a key={id} href={`#/${id}`}>
              <span className="hubs-fig"><WorkspaceDrawing id={id} accent={null} fit /></span>
              <span className="hubs-name">{w.name}</span>
              <span className="hubs-purpose">{w.purpose}</span>
              {going > 0 && <span className="hubs-running">{going} running</span>}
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
        !error && <p className="home-none">{runs === null ? "Loading…" : "Nothing running."}</p>
      )}
    </div>
  );
}
