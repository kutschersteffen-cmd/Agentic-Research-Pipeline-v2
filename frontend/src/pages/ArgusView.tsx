import { Count } from "../components/Count";
import { useState } from "react";
import { Progress } from "../components/ui/Progress";
import { useQuery } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { useRunSelection } from "../components/argus/RunPanel";
import { ARGUS_RUN_TYPES, companiesSummary, label, runHeadline } from "../lib/argusStart";
import { api } from "../api/client";
import { useShowPanel } from "../lib/contextPanel";
import { activatable } from "../lib/activatable";
import { runTypeLabel, when } from "../lib/runs";
import { isActive, listedRuns, runPercent } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import type { RunManifest } from "../types";
import { StatusPill } from "../components/StatusPill";
import { Icon, RunIcon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { EmptyCard } from "../components/EmptyCard";
import { GAP } from "../lib/gap";

type StatusFilter = "all" | "draft" | "running" | "failed" | "completed";

/** `#/argus[?run=<id>]`: dense Argus command center with status filters, direct Glasbox jump, and run details in the panel. */
export function ArgusView({ search }: { search: string }) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const list = useQuery(runListQuery);
  const runs = listedRuns(list.data ?? []);
  // Extractions that are set up but not started: they have no run yet, so this list is the way back to them.
  const flows = useQuery({ queryKey: ["argus", "flows"], queryFn: () => api.listArgusFlows(), retry: false });
  const drafts = (flows.data?.flows ?? [])
    .filter((f) => !f.run_id && f.companies.length > 0);
  const known = (n: number) => (list.data ? n : undefined); // no count while the runs are unknown
  const activeCount = runs.filter((r) => isActive(r)).length;
  const failedCount = runs.filter((r) => r.status === "failed").length;
  const doneCount = runs.filter((r) => r.status === "completed").length;
  const visible = runs.filter((r) =>
    filter === "all" ? true
      : filter === "running" ? isActive(r)
        : r.status === filter,
  );
  const nothing = list.isSuccess && flows.isSuccess && runs.length === 0 && drafts.length === 0;
  const start = <a className="button-link" href="#/argus/new"><Icon name="Start" />Start extraction</a>;
  const wanted = new URLSearchParams(search).get("run");
  const chosen = visible.find((r) => r.run_id === wanted) ?? runs.find((r) => r.run_id === wanted) ?? visible[0] ?? null;
  useRunSelection(chosen);
  const showPanel = useShowPanel(); // closed until a run is picked

  const runRow = (r: RunManifest) => (
    <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `#/argus?run=${encodeURIComponent(r.run_id)}`; showPanel(); })}>
      <td className="run-name" title={r.run_id}>{label(r)}</td>
      <td className="run-type"><RunIcon type={r.run_type} />{runTypeLabel(r.run_type)}</td>
      <td><StatusPill status={r.status} /></td>
      <td className="mono r">{r.company_count === 0 ? "—" : isActive(r) ? <Progress percent={runPercent(r)}>{r.completed_count + r.failed_count}/{r.company_count}</Progress> : r.completed_count + r.failed_count === r.company_count ? r.company_count.toLocaleString("en-US") : `${r.completed_count + r.failed_count} of ${r.company_count}`}</td>
      <td className="mono">{when(r.created_at)}</td>
      <td>
        {ARGUS_RUN_TYPES.includes(r.run_type) && (
          <>
            <a href={`#/argus/glasbox/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()} aria-label={`Progress of ${runHeadline(r)}`}>Progress</a>
            {GAP}
            <a href={`#/argus/run/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()} aria-label={`Open run ${runHeadline(r)}`}>Open</a>
          </>
        )}
      </td>
    </tr>
  );

  return (
    <section className="scr">
      <ScreenHead title="Overview" />
      {nothing ? <EmptyCard title="No runs yet" text="Pick a schema and a few companies. ARP reads their reports and cites the page of every value.">{start}</EmptyCard> : <>
      <div className="bar-row">
      <div className="chips" role="group" aria-label="Filter runs by status">
        {([["all", "All", flows.data ? known(runs.length + drafts.length) : undefined], ["draft", "Drafts", flows.data ? drafts.length : undefined], ["running", "Running", known(activeCount)], ["failed", "Failed", known(failedCount)], ["completed", "Completed", known(doneCount)]] as [StatusFilter, string, number | undefined][]).map(([id, text, n]) => (
          <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{text}<Count n={n} /></button>
        ))}
      </div>
      {start}
      </div>
      {list.isError && <LoadError what="Runs" error={list.error} />}
      {flows.isError && <LoadError what="The drafts" error={flows.error} onRetry={() => void flows.refetch()} />}
      <div className="wb-scroll wb-fixed" role="region" aria-label="Runs" tabIndex={0}>
        <table className="plain-table phone-rows">
          <thead>
            <tr><th scope="col">Run</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col" className="r">Companies</th><th scope="col">Started</th><th scope="col"><span className="visually-hidden">Open</span></th></tr>
          </thead>
          <tbody>
            {visible.filter(isActive).map(runRow)}
            {(filter === "all" || filter === "draft") && drafts.map((d) => (
              <tr key={d.flow_id} {...activatable(() => { window.location.hash = `#/argus/${d.flow_id}/1`; })}>
                <td className="run-name">{companiesSummary(d.companies.map((c) => c.name))}</td>
                <td>{runTypeLabel("extraction")}</td>
                <td><StatusPill status="draft" /></td>
                <td />
                <td className="mono">{when(d.created_at)}</td>
                <td><a href={`#/argus/${d.flow_id}/1`} onClick={(e) => e.stopPropagation()} aria-label={`Continue ${companiesSummary(d.companies.map((c) => c.name))}`}>Continue</a></td>
              </tr>
            ))}
            {visible.filter((r) => !isActive(r)).map(runRow)}
          </tbody>
        </table>
        {list.isPending && <p className="scr-empty loading" role="status">Loading…</p>}
        {list.isSuccess && visible.length === 0 && (filter === "draft" || filter === "all" ? drafts.length === 0 : true) && <p className="scr-empty">{filter === "all" ? "No runs yet." : <>No run with this status. <button type="button" className="link-button" onClick={() => setFilter("all")}>Show all</button></>}</p>}
      </div>
      </>}
    </section>
  );
}
