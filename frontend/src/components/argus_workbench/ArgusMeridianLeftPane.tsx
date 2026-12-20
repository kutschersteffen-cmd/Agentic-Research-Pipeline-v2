import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { companiesSummary } from "../../lib/argusStart";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runTypeLabel } from "../../lib/runs";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
import type { ScreenDotState } from "../../lib/workbenchGuidance";
import type { ArgusDraft, RunManifest } from "../../types";
import { DotStepper } from "../workbench/DotStepper";
import { flowSteps } from "../workbench/FlowStepList";

const WORKFLOW_LINKS: [string, string][] = [
  ["#/argus", "Overview"],
  ["#/argus/new", "Extraction"],
  ["#/argus/desk", "Research Desk"],
];

const OPERATION_LINKS: [string, string][] = [
  ["#/argus/glasbox", "Glasbox"],
  ["#/argus/review", "Review"],
  ["#/argus/runs", "Run history"],
  ["#/argus/inspector", "Inspector"],
  ["#/argus/docs", "Docs page"],
];

const ALL_HREFS = [...WORKFLOW_LINKS, ...OPERATION_LINKS].map(([href]) => href);

interface Props {
  hash: string;
  search: string;
  runs: RunManifest[];
  drafts: ArgusDraft[];
  flowsFetching?: boolean;
  statusDots: Record<string, ScreenDotState>;
  onPick: () => void;
}

/** Zone 1 — 1:1 Meridian × Argus Left Panel (228px, `.wb-list` compatible for all E2E & unit tests). */
export function ArgusMeridianLeftPane({ hash, search, runs, drafts, flowsFetching = false, statusDots, onPick }: Props) {
  const [extractionOpen, setExtractionOpen] = useState(true);
  const [runsOpen, setRunsOpen] = useState(true);

  const parts = hash.replace(/^#\/?/, "").split("/");
  const second = parts[1];
  const third = parts[2];
  const isOverview = parts[0] === "argus" && !second;
  const isFlowRoute = parts[0] === "argus" && (second === "new" || (!!second && !ARGUS_SCREENS.has(second)));
  const flowId = isFlowRoute && second && second !== "new" ? decodeURIComponent(second) : null;

  const flowQuery = useQuery({
    queryKey: ["argus", "flow", flowId],
    queryFn: () => api.getArgusFlow(flowId!),
    enabled: !!flowId,
    staleTime: 0,
  });

  const here = isFlowRoute ? "#/argus/new" : currentHref(hash, ALL_HREFS);
  const selectedRun = new URLSearchParams(search).get("run");
  const sortedRuns = [...runs].sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b)).slice(0, 6);

  const renderLinkRow = ([href, label]: [string, string]) => {
    const active = here === href;
    const dot = statusDots[href] ?? (active ? "active" : "idle");
    const isExtraction = href === "#/argus/new";
    const showSteps = isExtraction && isFlowRoute;
    return (
      <li key={href}>
        <div className={`ag-pd-proc-row${active && !showSteps ? " on" : ""}`}>
          <a
            className="ag-pd-proc-link"
            href={href}
            aria-current={active ? "page" : undefined}
          >
            <span className={`ag-pd-dot ${dot}`} aria-hidden="true" />
            <span>{label}</span>
          </a>
          {showSteps && (
            <button
              type="button"
              className="ag-pd-chev"
              aria-label={extractionOpen ? "Collapse extraction steps" : "Expand extraction steps"}
              aria-expanded={extractionOpen}
              onClick={() => setExtractionOpen((v) => !v)}
            >
              {extractionOpen ? "▾" : "▸"}
            </button>
          )}
        </div>
        {showSteps && extractionOpen && (
          <div className="ag-pd-tree">
            <DotStepper steps={flowSteps(flowId, third, flowQuery.data?.run_id ?? null)} />
          </div>
        )}
      </li>
    );
  };

  return (
    <aside
      className="wb-list ag-pd-left"
      aria-label="Argus View"
      onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}
    >
      <div className="ag-pd-pane-head">
        <div className="ag-pd-pane-title">
          <span className="ag-pd-pane-sq" aria-hidden="true" />
          <h2>Argus View</h2>
        </div>
        <span className="mono dim">{runs.length} runs</span>
      </div>

      <nav className="ag-pd-nav-body" aria-label="Argus View screens">
        <div className="ag-pd-nav-sec">
          <div className="ag-pd-nav-lbl">Workflow</div>
          <ul>{WORKFLOW_LINKS.map(renderLinkRow)}</ul>
        </div>

        <div className="ag-pd-nav-sec">
          <div className="ag-pd-nav-lbl">Operations</div>
          <ul>{OPERATION_LINKS.map(renderLinkRow)}</ul>
        </div>

        {isOverview && (
          <div className="ag-pd-nav-sec">
            <div className="ag-pd-sec-head">
              <h3>Recent runs</h3>
              <button
                type="button"
                className="ag-pd-chev"
                aria-label={runsOpen ? "Collapse recent runs" : "Expand recent runs"}
                aria-expanded={runsOpen}
                onClick={() => setRunsOpen((v) => !v)}
              >
                {runsOpen ? "▾" : "▸"}
              </button>
            </div>
            {runsOpen && (
              <ul>
                {sortedRuns.map((r) => {
                  const st = r.status === "running" ? "run" : r.status === "failed" ? "fail" : r.status === "completed" ? "done" : "warn";
                  return (
                    <li key={r.run_id}>
                      <div className={`ag-pd-proc-row${selectedRun === r.run_id ? " on" : ""}`}>
                        <a
                          className="ag-pd-proc-link"
                          href={`#/argus?run=${encodeURIComponent(r.run_id)}`}
                          aria-current={selectedRun === r.run_id ? "true" : undefined}
                          title={`${runTypeLabel(r.run_type)} · ${r.status}`}
                        >
                          <span className={`ag-pd-dot ${st}`} aria-hidden="true" />
                          <span className="mono">{r.run_id}</span>
                        </a>
                      </div>
                    </li>
                  );
                })}
                {sortedRuns.length === 0 && <li className="ag-pd-runs-empty">No runs yet.</li>}
              </ul>
            )}
          </div>
        )}

        {isOverview && drafts.length > 0 && !flowsFetching && (
          <div className="ag-pd-nav-sec">
            <div className="ag-pd-nav-lbl">In setup</div>
            <ul>
              {drafts.slice(0, 5).map((d) => (
                <li key={d.flow_id}>
                  <div className="ag-pd-proc-row">
                    <a className="ag-pd-proc-link" href={`#/argus/${encodeURIComponent(d.flow_id)}/1`}>
                      <span className="ag-pd-dot warn" aria-hidden="true" />
                      <span>{d.companies.length > 0 ? companiesSummary(d.companies.map((c) => c.name)) : "New extraction"}</span>
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>

      <div className="ag-pd-legend" aria-label="Status indicator key">
        <span><i className="done" />Done</span>
        <span><i className="run" />Running</span>
        <span><i className="warn" />Review</span>
        <span><i className="fail" />Issue</span>
      </div>
    </aside>
  );
}
