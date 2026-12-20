import { Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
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

/** Full-bleed 1:1 Meridian × Argus 3-Pane React Workbench shell (matching Theme Lab #683).
 * Wraps all Argus routes while preserving every existing backend hook, ContextPanel, and E2E selector. */
export function ArgusMeridianShell({
  hash,
  search,
  inboxCount,
  leftHidden,
  contextPanelShown,
  onSearch,
  onPick,
  children,
}: Props) {
  const [rightOpen, setRightOpen] = useState(true);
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

  const badgeTone = !activeRun
    ? "idle"
    : activeRun.status === "running"
      ? "run"
      : activeRun.status === "failed"
        ? "fail"
        : activeRun.status === "completed"
          ? "done"
          : "warn";

  // Yield the static right inspector on ArgusFlow (which renders its own split rail & FlowSetup) or whenever ContextPanel is open.
  const showRight = rightOpen && !contextPanelShown && !isFlowRoute;

  function onSelectContext(value: string) {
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
  }

  const selectValue = activeRun ? `run:${activeRun.run_id}` : drafts[0] ? `flow:${drafts[0].flow_id}` : "";

  return (
    <div className="ag-pd" data-testid="argus-meridian-workbench">
      <header className="ag-pd-topbar">
        <div className="ag-pd-brand-wrap">
          <a className="ag-pd-brand-mark" href="#/argus">
            <span className="ag-pd-brand-sq" aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                <path d="M2 12.5h12M3.5 12.5V7h2.5v5.5M7 12.5V3.5h2.5v9M10.5 12.5V5.5h2.5v7" />
              </svg>
            </span>
            <span>
              <span className="ag-pd-brand-title">ARGUS VIEW</span>
              <span className="ag-pd-brand-sub">ARP v2 Research</span>
            </span>
          </a>
          <span className="ag-pd-sep" aria-hidden="true">/</span>
          <select
            className="ag-pd-select"
            aria-label="Switch active Argus study or run"
            value={selectValue}
            onChange={(e) => onSelectContext(e.target.value)}
          >
            {runs.length === 0 && drafts.length === 0 && <option value="">No active study</option>}
            {runs.length > 0 && (
              <optgroup label="Extraction & Argus Runs">
                {runs.slice(0, 20).map((r) => (
                  <option key={r.run_id} value={`run:${r.run_id}`}>
                    {r.run_id} ({r.status.replace(/_/g, " ")})
                  </option>
                ))}
              </optgroup>
            )}
            {drafts.length > 0 && (
              <optgroup label="Draft Studies">
                {drafts.map((d) => (
                  <option key={d.flow_id} value={`flow:${d.flow_id}`}>
                    Draft · {d.flow_id}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
          <span className={`ag-pd-pill ${badgeTone}`}>
            {activeRun ? activeRun.status.replace(/_/g, " ") : drafts.length > 0 ? "Draft" : "Ready"}
          </span>
        </div>

        <div className="ag-pd-top-actions">
          <button type="button" className="ag-pd-btn" title="Open Command Palette (⌘K)" onClick={onSearch}>
            <span className="mono">⌘K</span>
          </button>
          <span className="ag-pd-btn" aria-label={`Role: ${role}`}>
            Role: <strong style={{ textTransform: "capitalize" }}>{role}</strong>
          </span>
          <button
            type="button"
            className="ag-pd-btn pri"
            onClick={() => { window.location.hash = "#/argus/new"; }}
          >
            New extraction
          </button>
          <button
            type="button"
            className={`ag-pd-btn${showRight ? " on" : ""}`}
            aria-pressed={showRight}
            onClick={() => setRightOpen((v) => !v)}
          >
            Summary
          </button>
        </div>
      </header>

      <div className={`ag-pd-workspace${leftHidden ? " no-left" : ""}${!showRight ? " no-right" : ""}`}>
        {!leftHidden && (
          <ArgusMeridianLeftPane
            hash={hash}
            search={search}
            runs={runs}
            drafts={drafts}
            flowsFetching={flowsQuery.isFetching}
            statusDots={statusDots}
            onPick={onPick}
          />
        )}
        <div className="ag-pd-main">
          <Suspense fallback={<p className="muted" role="status">Loading…</p>}>
            {children}
          </Suspense>
        </div>
        {showRight && (
          <ArgusMeridianRightPane
            runs={runs}
            drafts={drafts}
            activeRun={activeRun}
            inboxCount={inboxCount}
            role={role}
          />
        )}
      </div>
    </div>
  );
}
