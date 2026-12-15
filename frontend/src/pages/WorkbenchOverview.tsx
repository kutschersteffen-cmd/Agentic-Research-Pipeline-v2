import "../styles/screenLinear.css";
import "../styles/workbenchOverview.css";
import { useState, type ComponentType } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DecisionPanel } from "../components/DecisionPanel";
import { useRuns } from "../lib/hubData";
import { frameworksApi } from "../lib/frameworks";
import { WORKSPACES, type WorkspaceId } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { canResumeRun, dayMonth, runTypeLabel } from "../lib/runs";
import { screenRulesApi, useCatalogMetrics } from "../lib/screenRules";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { useResume } from "../lib/useResume";
import { itemsOf, oldestFirst, percentDone, workspaceActivity } from "../lib/workspacePage";
import { exportRows, feedRows, frameworkRows, issueRows, ratingRows, ruleRows, schemaRows, securityMasterRows, taxonomyRows, type InventoryRow } from "../lib/workbenchInventory";
import type { RunManifest, Taxonomy } from "../types";

// The overview of Design Studio and Data Hub (spec research-workbench, slice 9; prototype `#methods` and `#reference`): what the workspace
// holds, one table per kind with a name, a detail and a status. Then what needs a decision and what runs. No frames.

type Body = ComponentType<{ columns: Columns }>;
type Columns = [string, string, string];
type Kind = { id: string; label: string; Body: Body };
const KINDS: Record<"transitionIntel" | "dataHub", { lead: string; columns: Columns; kinds: Kind[]; note: string }> = {
  transitionIntel: {
    lead: "How the house measures. Every schema, framework, rule, rating model and taxonomy is versioned and ratified.",
    columns: ["Name", "Scope", "Status"],
    kinds: [
      { id: "schemas", label: "Schemas", Body: Schemas },
      { id: "frameworks", label: "Frameworks", Body: Frameworks },
      { id: "rules", label: "Rules", Body: Rules },
      { id: "ratings", label: "Rating models", Body: Ratings },
      { id: "taxonomies", label: "Taxonomies", Body: Taxonomies },
    ],
    note: "Benchmarks are listed under Definitions.",
  },
  dataHub: {
    lead: "Everything every page reads.",
    columns: ["Item", "Detail", "Status"],
    kinds: [
      { id: "securities", label: "Security master", Body: SecurityMaster },
      { id: "feeds", label: "Feeds", Body: Feeds },
      { id: "issues", label: "Data issues", Body: Issues },
      { id: "exports", label: "Exports", Body: Exports },
    ],
    note: "The issuer view is the Data Library in the list on the left.",
  },
};

export function WorkbenchOverview({ id }: { id: Extract<WorkspaceId, "transitionIntel" | "dataHub"> }) {
  const w = WORKSPACES.find((x) => x.id === id)!;
  const { runs, error, retry } = useRuns();
  const itemsQuery = useQuery(reviewItemsQuery);
  const items = oldestFirst(itemsOf(w, itemsQuery.data ?? []), runs ?? []);
  const running = runs ? workspaceActivity(w, runs) : null;
  const { lead, columns, kinds, note } = KINDS[id];
  const [kind, setKind] = useState(kinds[0].id);
  const Active = kinds.find((k) => k.id === kind)!.Body;
  return (
    <div className="page scr-page scr-flat wb-overview">
      <header className="wbo-title">
        <h1>{w.name}</h1>
        <p className="scr-lead">{lead}</p>
      </header>
      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. <button type="button" className="link-button" onClick={retry}>Retry</button>
        </p>
      )}
      <Decisions items={items} />
      {running && <RunsNow {...running} onResumed={retry} />}
      <section aria-label={`What ${w.name} holds`}>
        <div className="sub-nav" role="group" aria-label="Kind">
          {kinds.map((k) => (
            <button key={k.id} type="button" aria-pressed={kind === k.id} onClick={() => setKind(k.id)}>{k.label}</button>
          ))}
        </div>
        <Active key={kind} columns={columns} />
        <p className="muted wbo-note">{note}</p>
      </section>
    </div>
  );
}

/** One kind's table: a name that links to the screen that edits it, a detail and a status. */
function Table({ columns, rows, isPending, error }: { columns: Columns; rows: InventoryRow[]; isPending: boolean; error: Error | null }) {
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (isPending) return <p className="muted" role="status">Loading…</p>;
  if (rows.length === 0) return <p className="muted">Nothing here yet.</p>;
  return (
    <table className="data-table stack-on-phone">
      <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <td data-label={columns[0]}><a href={r.href}>{r.name}</a></td>
            <td data-label={columns[1]}>{r.detail}</td>
            <td data-label={columns[2]}>{r.status}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A kind whose rows come from one query. */
function useTable<T>(key: unknown[], fn: () => Promise<T>, rows: (data: T) => InventoryRow[]) {
  const q = useQuery({ queryKey: key, queryFn: fn });
  return { rows: q.data ? rows(q.data) : [], isPending: q.isPending, error: q.error };
}

function Schemas({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["schema-overview"], () => api.schemasOverview(), schemaRows)} />;
}
function Frameworks({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["frameworks"], frameworksApi.list, frameworkRows)} />;
}
function Rules({ columns }: { columns: Columns }) {
  const { names } = useCatalogMetrics();
  const alerts = useQuery({ queryKey: ["monitoring-rules"], queryFn: api.listMonitoringRules });
  const screens = useQuery({ queryKey: ["screen-rules"], queryFn: screenRulesApi.list });
  const rows = alerts.data && screens.data ? ruleRows(alerts.data, screens.data, names) : [];
  return <Table columns={columns} rows={rows} isPending={alerts.isPending || screens.isPending} error={alerts.error ?? screens.error} />;
}
function Ratings({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["ratings"], api.listRatings, ratingRows)} />;
}
function Taxonomies({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["taxonomies"], async () => (await api.listTaxonomies()).taxonomies as Taxonomy[], taxonomyRows)} />;
}
function SecurityMaster({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["security-master"], api.securityMasterStatus, securityMasterRows)} />;
}
function Feeds({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["feeds"], async () => (await api.listFeeds()).feeds, feedRows)} />;
}
function Issues({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["data-issues"], async () => (await api.listIssues()).issues, issueRows)} />;
}
function Exports({ columns }: { columns: Columns }) {
  return <Table columns={columns} {...useTable(["outputs"], async () => (await api.listOutputs()).outputs, exportRows)} />;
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
