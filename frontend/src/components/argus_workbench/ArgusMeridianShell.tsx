import { Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runListQuery } from "../../lib/sharedQueries";
import { ARGUS_SCREENS } from "../../lib/sidebar";
import { settingsFlow } from "../workbench/flowSteps";
import { LeftPane } from "../workbench/WorkbenchShell";
import { ArgusMeridianLeftPane } from "./ArgusMeridianLeftPane";
import "../../styles/argusMeridian.css";
import "../../styles/argusType.css";

interface Props {
  hash: string;
  search: string;
  inboxCount: number;
  onPick: () => void;
  children: ReactNode;
}

/** Argus View's page frame (Reference Prototype B, arpv2_workbench_v2.html): the process pane goes to the shell's left column
 * (`LeftPane`), the page fills the rest. What belongs to the current screen shows in the app's context panel, which stays closed
 * until a pick (Steffen 2026-12-15). No top bar: the extraction and its pages live in the process pane. */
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

  // A dry run of a project's workbench is not an extraction of its own: the pane never shows its pages.
  const runs = useMemo(
    () => (runsQuery.data ?? []).filter((r) => r.params?.workbench_id == null).sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b)),
    [runsQuery.data],
  );
  const drafts = useMemo(() => (flowsQuery.data?.flows ?? []).filter((f) => !f.run_id), [flowsQuery.data]);

  const parts = hash.replace(/^#\/?/, "").split("/");
  const isFlowRoute = parts[0] === "argus" && (parts[1] === "new" || (!!parts[1] && !ARGUS_SCREENS.has(parts[1])));
  const routeRunId = (parts[1] === "glasbox" || parts[1] === "run" || parts[1] === "run-review" || parts[1] === "review" || parts[1] === "inspector") && parts[2]
    ? decodeURIComponent(parts[2])
    : new URLSearchParams(search).get("run");

  const flows = flowsQuery.data?.flows;
  const flowRouteId = isFlowRoute && parts[1] !== "new" ? decodeURIComponent(parts[1]) : settingsFlow(parts, search);
  // An extraction already started is known by its run, whatever step of it is on screen.
  const flowRunId = flowRouteId ? flows?.find((f) => f.flow_id === flowRouteId)?.run_id : null;

  // The pane's pages belong to an extraction run or a draft: a theme or RFP run has none (F1-12).
  const extractions = useMemo(() => runs.filter((r) => r.run_type === "extraction"), [runs]);
  const routeExtraction = flowRouteId ? (flowRunId ? `run:${flowRunId}` : `flow:${flowRouteId}`)
    : extractions.some((r) => r.run_id === routeRunId) ? `run:${routeRunId}` : null;
  // The extraction stays on the pages that are not about one, such as Overview or a project.
  const [kept, setKept] = useState<string | null>(null);
  if (routeExtraction && routeExtraction !== kept) setKept(routeExtraction);
  const known = (v: string) => extractions.some((r) => `run:${r.run_id}` === v) || drafts.some((d) => `flow:${d.flow_id}` === v);
  const extraction = routeExtraction ?? (kept && known(kept) ? kept : null)
    ?? (extractions[0] ? `run:${extractions[0].run_id}` : drafts[0] ? `flow:${drafts[0].flow_id}` : "");
  const extractionFlowId = extraction.startsWith("flow:") ? extraction.slice(5) : flows?.find((f) => `run:${f.run_id}` === extraction)?.flow_id ?? null;

  return (
    <div className="ag-pd" data-testid="argus-meridian-workbench">
      <LeftPane>
        <ArgusMeridianLeftPane
          hash={hash}
          flowId={extractionFlowId}
          inboxCount={inboxCount}
          extraction={extraction}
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
