import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { WorkspaceDrawing } from "../components/WorkspaceDrawing";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { age, greeting, openValues, type InboxRow } from "../lib/inbox";
import { useRuns } from "../lib/hubData";
import { WORKSPACES } from "../lib/processes";
import { useRunProgress } from "../lib/runList";
import { runTitle, stepBar } from "../lib/runningNow";
import { useInboxRows } from "../lib/useInbox";
import { RAIL_WORKSPACES } from "../lib/workbench";
import type { RunManifest } from "../types";
import "../styles/inbox.css";

const WEEK_MS = 7 * 24 * 3600 * 1000;

type Row = Pick<InboxRow, "key" | "item" | "subject" | "why" | "since" | "href"> & { kind: string };

const go = (href: string) => () => { window.location.hash = href.slice(1); };

/** One table of rows that open somewhere: a click on the row follows the link in its Item cell. */
function DecisionTable({ rows, now }: { rows: Row[]; now: Date }) {
  return (
    <table className="home-table home-five">
      <thead><tr><th>Kind</th><th>Item</th><th>Company or theme</th><th>Why it waits</th><th>Age</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} data-href={r.href} onClick={go(r.href)}>
            <td>{r.kind}</td>
            <td><a href={r.href}>{r.item}</a></td>
            <td>{r.subject}</td>
            <td>{r.why}</td>
            <td>{age(r.since, now)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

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

/** `#/home`: what needs a decision (the Inbox and what the workspaces wait on), the five workspaces, and what runs now. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const inbox = useInboxRows();
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const now = new Date();

  const rows = useMemo<Row[]>(() => {
    const created = new Map((runs ?? []).map((r) => [r.run_id, r.created_at]));
    const values = inbox.items.filter((i) => i.kind === "value" || i.kind === "conflict");
    const waiting = openValues(inbox.items);
    const second = queue.data?.items?.length ?? 0;
    const since = values.map((i) => created.get(i.run_id)).filter((c): c is string => !!c).sort()[0] ?? null;
    const failed = (runs ?? []).filter((r) => r.status === "failed" && Date.now() - new Date(r.created_at).getTime() <= WEEK_MS);
    return [
      ...inbox.rows.map((r) => ({ ...r, kind: r.kind as string })),
      ...(waiting > 0 ? [{ key: "values", kind: "Values", item: `Argus Review: ${waiting} extracted ${waiting === 1 ? "value" : "values"}`, subject: "—", why: "Flagged for a decision", since, href: "#/argus/review" }] : []),
      ...(second > 0 ? [{ key: "stewardship", kind: "Stewardship", item: `StewardIQ Review: ${second} ${second === 1 ? "item" : "items"} for a second person`, subject: "—", why: "Waiting for a second person", since: null, href: "#/stewardship/review" }] : []),
      ...failed.map((r) => ({ key: `failed/${r.run_id}`, kind: "Failed run", item: runTitle(r).text, subject: "—", why: r.error ?? "The run failed", since: r.created_at, href: runTitle(r).href })),
    ];
  }, [inbox.rows, inbox.items, runs, queue.data]);
  const running = (runs ?? []).filter((r) => r.status === "running");
  const incomplete = inbox.failed || queue.isError || !!error;
  const known = inbox.loaded && runs !== null && !error && queue.isSuccess;

  return (
    <div className="home">
      <h1>{greeting(now)}</h1>
      <nav className="home-counts" aria-label="Work queue totals">
        <a href="#/inbox">Inbox decisions<strong>{inbox.loaded ? inbox.rows.length : "—"}</strong></a>
        <a href="#/argus/review">Values to check<strong>{inbox.loaded ? openValues(inbox.items) : "—"}</strong></a>
        <a href="#/stewardship/review">Second reviews<strong>{queue.isSuccess ? queue.data?.items?.length ?? "—" : "—"}</strong></a>
        <a href="#/argus/runs">Running · all runs<strong>{runs && !error ? `${running.length} / ${runs.length}` : "—"}</strong></a>
      </nav>

      <h2>Needs your decision {rows.length > 0 && <span>{rows.length}</span>}</h2>
      <p className="muted">Values and second reviews each occupy one row. Failed runs from the past seven days appear here too.</p>
      {inbox.failed && <p role="alert">{inbox.missing} unavailable. <button onClick={inbox.retry}>Retry Inbox</button></p>}
      {queue.isError && <p role="alert">StewardIQ queue unavailable. <button onClick={() => void queue.refetch()}>Retry queue</button></p>}
      {incomplete && <p role="status">Decision counts are incomplete. Previously loaded rows may be stale.</p>}
      {rows.length > 0 ? <DecisionTable rows={rows} now={now} /> : !incomplete && <p className="home-none">{known ? "Nothing needs you." : "Loading…"}</p>}

      <h2>Workspaces</h2>
      <div className="hubs">
        {RAIL_WORKSPACES.map((id) => {
          const w = WORKSPACES.find((x) => x.id === id)!;
          return (
            <a key={id} href={`#/${id}`}>
              <span className="hubs-fig"><WorkspaceDrawing id={id} accent={null} fit /></span>
              <span className="hubs-name">{w.name}</span>
              <span className="hubs-purpose">{w.purpose}</span>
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
        <table className="home-table">
          <thead><tr><th>Run</th><th>Progress</th><th>Now</th></tr></thead>
          <tbody>{running.map((r) => <RunningRow key={r.run_id} run={r} />)}</tbody>
        </table>
      ) : (
        !error && <p className="home-none">{runs === null ? "Loading…" : "Nothing running."}</p>
      )}
    </div>
  );
}
