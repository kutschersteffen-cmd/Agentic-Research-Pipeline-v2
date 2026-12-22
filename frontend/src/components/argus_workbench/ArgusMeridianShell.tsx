import { Suspense, useCallback, useEffect, useMemo, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runListQuery } from "../../lib/sharedQueries";
import { ARGUS_SCREENS } from "../../lib/sidebar";
import { computeStatusDots } from "../../lib/workbenchGuidance";
import { settingsFlow } from "../workbench/flowSteps";
import { LeftPane } from "../workbench/WorkbenchShell";
import { ArgusMeridianLeftPane } from "./ArgusMeridianLeftPane";
import "../../styles/argusMeridian.css";

interface Props {
  hash: string;
  search: string;
  inboxCount: number;
  onPick: () => void;
  children: ReactNode;
}

/** Argus View's page frame (Reference Prototype B, arpv2_workbench_v2.html): the process pane goes to the shell's left column
 * (`LeftPane`), the page fills the rest. What belongs to the current screen shows in the app's context panel, which stays closed
 * until a pick (Steffen 2026-12-15). No top bar: the ACTIVE STUDY selector and the workflow tree live in the process pane. */
export function ArgusMeridianShell({ hash, search, inboxCount, onPick, children }: Props) {
  const runsQuery = useQuery(runListQuery);
  const flowsQuery = useQuery({
    queryKey: ["argus", "flows"],
    queryFn: () => api.listArgusFlows(),
    staleTime: 0,
    retry: false,
  });
  const refetchFlows = flowsQuery.refetch;
  useEffect(() => {
    void refetchFlows();
  }, [hash, refetchFlows]);

  // A dry run of a project's workbench is not a study: it is never the active study nor counted in the pane.
  const runs = useMemo(
    () => (runsQuery.data ?? []).filter((r) => r.params?.workbench_id == null).sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b)),
    [runsQuery.data],
  );
  const drafts = useMemo(() => (flowsQuery.data?.flows ?? []).filter((f) => !f.run_id), [flowsQuery.data]);
  const statusDots = useMemo(() => computeStatusDots(runs, inboxCount), [runs, inboxCount]);

  const parts = hash.replace(/^#\/?/, "").split("/");
  const isFlowRoute = parts[0] === "argus" && (parts[1] === "new" || (!!parts[1] && !ARGUS_SCREENS.has(parts[1])));
  const routeRunId = (parts[1] === "glasbox" || parts[1] === "run" || parts[1] === "run-review" || parts[1] === "review" || parts[1] === "inspector") && parts[2]
    ? decodeURIComponent(parts[2])
    : new URLSearchParams(search).get("run");

  const runFlow = useMemo(() => (routeRunId ? flowsQuery.data?.flows.find((f) => f.run_id === routeRunId) : null) ?? null, [flowsQuery.data, routeRunId]);

  // A study is an extraction run: the selector never offers (or falls back to) a theme or RFP run (F1-12).
  const studies = useMemo(() => runs.filter((r) => r.run_type === "extraction"), [runs]);
  const activeRun = useMemo(
    () => runs.find((r) => r.run_id === routeRunId) ?? studies[0] ?? null,
    [runs, studies, routeRunId],
  );
  const flowRouteId = isFlowRoute && parts[1] !== "new" ? decodeURIComponent(parts[1]) : settingsFlow(parts, search);
  // An extraction already started is known by its run, whatever step of it is on screen.
  const flowRunId = flowRouteId ? flowsQuery.data?.flows.find((f) => f.flow_id === flowRouteId)?.run_id : null;

  const onSelectContext = useCallback((value: string) => {
    if (!value) return;
    if (value.startsWith("flow:")) {
      window.location.hash = `#/argus/${encodeURIComponent(value.slice(5))}/1`;
      return;
    }
    const runId = value.slice(4);
    if (parts[1] === "glasbox") window.location.hash = `#/argus/glasbox/${encodeURIComponent(runId)}`;
    else if (parts[1] === "inspector") window.location.hash = `#/argus/inspector/${encodeURIComponent(runId)}`;
    else if (parts[1] === "review") window.location.hash = `#/argus/review/${encodeURIComponent(runId)}`;
    else if (parts[1] === "run" || parts[1] === "run-review") window.location.hash = `#/argus/${parts[1]}/${encodeURIComponent(runId)}`; // the same page for the new study (F1-16)
    else if (parts[0] === "argus" && !parts[1]) window.location.hash = `#/argus?run=${encodeURIComponent(runId)}`;
    else window.location.hash = `#/argus/run/${encodeURIComponent(runId)}`; // a page about no run: the chosen study's own page, not the overview
  }, [parts]);

  const selectValue = flowRouteId && drafts.some((d) => d.flow_id === flowRouteId) ? `flow:${flowRouteId}`
    : flowRunId ? `run:${flowRunId}` : activeRun ? `run:${activeRun.run_id}` : drafts[0] ? `flow:${drafts[0].flow_id}` : "";

  return (
    <div className="ag-pd" data-testid="argus-meridian-workbench">
      <LeftPane>
        <ArgusMeridianLeftPane
          hash={hash}
          search={search}
          runs={runs}
          drafts={drafts}
          runFlow={runFlow}
          inboxCount={inboxCount}
          selectValue={selectValue}
          onSelectContext={onSelectContext}
          flowsFetching={flowsQuery.isFetching}
          statusDots={statusDots}
          onPick={onPick}
        />
      </LeftPane>
      <div className="ag-pd-main">
        <Suspense fallback={<p className="muted" role="status">Loading…</p>}>
          {children}
        </Suspense>
      </div>
    </div>
  );
}
