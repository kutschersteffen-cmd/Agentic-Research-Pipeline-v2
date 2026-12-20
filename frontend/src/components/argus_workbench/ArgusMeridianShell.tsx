import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useMe } from "../../lib/reviewer";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runListQuery } from "../../lib/sharedQueries";
import { ARGUS_SCREENS } from "../../lib/sidebar";
import { computeStatusDots } from "../../lib/workbenchGuidance";
import { ArgusMeridianLeftPane } from "./ArgusMeridianLeftPane";
import { ArgusMeridianRightPane } from "./ArgusMeridianRightPane";
import "../../styles/argusMeridian.css";

interface Props {
  hash: string;
  search: string;
  inboxCount: number;
  leftHidden: boolean;
  contextPanelShown: boolean;
  onSearch: () => void;
  onPick: () => void;
  children: ReactNode;
}

const DEFAULT_LEFT_W = 228;
const DEFAULT_RIGHT_W = 340;
const MIN_LEFT_W = 188;
const MAX_LEFT_W = 360;
const MIN_RIGHT_W = 260;
const MAX_RIGHT_W = 520;

/** Full-height 3-Pane Hairline Workbench shell implementing Reference Prototype B (arpv2_workbench_v2.html).
 * Left Process Pane (228px default, resizable) | Center Main Canvas (1fr) | Right Evidence/Context Pane (340px default, resizable).
 * No redundant top bar: ACTIVE STUDY selector and workflow tree live inside the Left Process Pane. */
export function ArgusMeridianShell({
  hash,
  search,
  inboxCount,
  leftHidden,
  contextPanelShown,
  onPick,
  children,
}: Props) {
  const [rightOpen, setRightOpen] = useState(true);
  const [leftW, setLeftW] = useState(DEFAULT_LEFT_W);
  const [rightW, setRightW] = useState(DEFAULT_RIGHT_W);
  const [resizing, setResizing] = useState<"left" | "right" | null>(null);
  const shellRef = useRef<HTMLDivElement>(null);
  const role = useMe()?.role ?? "analyst";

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

  const runs = useMemo(
    () => [...(runsQuery.data ?? [])].sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b)),
    [runsQuery.data],
  );
  const drafts = useMemo(() => (flowsQuery.data?.flows ?? []).filter((f) => !f.run_id), [flowsQuery.data]);
  const statusDots = useMemo(() => computeStatusDots(runs, inboxCount), [runs, inboxCount]);

  const parts = hash.replace(/^#\/?/, "").split("/");
  const isFlowRoute = parts[0] === "argus" && (parts[1] === "new" || (!!parts[1] && !ARGUS_SCREENS.has(parts[1])));
  const routeRunId = (parts[1] === "glasbox" || parts[1] === "run" || parts[1] === "review" || parts[1] === "inspector") && parts[2]
    ? decodeURIComponent(parts[2])
    : new URLSearchParams(search).get("run");

  const activeRun = useMemo(
    () => runs.find((r) => r.run_id === routeRunId) ?? runs.find((r) => r.run_type === "extraction") ?? runs[0] ?? null,
    [runs, routeRunId],
  );

  // Yield the static right inspector on ArgusFlow (which renders its own split rail & FlowSetup) or whenever ContextPanel is open.
  const showRight = rightOpen && !contextPanelShown && !isFlowRoute;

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
    else window.location.hash = `#/argus?run=${encodeURIComponent(runId)}`;
  }, [parts]);

  const selectValue = activeRun ? `run:${activeRun.run_id}` : drafts[0] ? `flow:${drafts[0].flow_id}` : "";

  useEffect(() => {
    if (!resizing) return;
    const onMove = (e: MouseEvent) => {
      const box = shellRef.current?.getBoundingClientRect();
      if (!box) return;
      if (resizing === "left") {
        setLeftW(Math.max(MIN_LEFT_W, Math.min(MAX_LEFT_W, Math.round(e.clientX - box.left))));
      } else {
        setRightW(Math.max(MIN_RIGHT_W, Math.min(MAX_RIGHT_W, Math.round(box.right - e.clientX))));
      }
    };
    const onUp = () => setResizing(null);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [resizing]);

  return (
    <div
      ref={shellRef}
      className={`ag-pd${resizing ? " resizing" : ""}`}
      data-testid="argus-meridian-workbench"
      style={{
        ["--ag-left-w" as string]: `${leftW}px`,
        ["--ag-right-w" as string]: `${rightW}px`,
      }}
    >
      {!leftHidden && (
        <>
          <ArgusMeridianLeftPane
            hash={hash}
            search={search}
            runs={runs}
            drafts={drafts}
            inboxCount={inboxCount}
            selectValue={selectValue}
            onSelectContext={onSelectContext}
            flowsFetching={flowsQuery.isFetching}
            statusDots={statusDots}
            onPick={onPick}
          />
          <div
            className={`ag-resizer${resizing === "left" ? " drag" : ""}`}
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize process pane"
            onMouseDown={(e) => {
              e.preventDefault();
              setResizing("left");
            }}
          />
        </>
      )}

      <div className="ag-pd-main">
        <Suspense fallback={<p className="muted" role="status">Loading…</p>}>
          {children}
        </Suspense>
      </div>

      {showRight && (
        <>
          <div
            className={`ag-resizer${resizing === "right" ? " drag" : ""}`}
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize evidence pane"
            onMouseDown={(e) => {
              e.preventDefault();
              setResizing("right");
            }}
          />
          <ArgusMeridianRightPane
            hash={hash}
            runs={runs}
            drafts={drafts}
            activeRun={activeRun}
            inboxCount={inboxCount}
            role={role}
            onClose={() => setRightOpen(false)}
          />
        </>
      )}
    </div>
  );
}
