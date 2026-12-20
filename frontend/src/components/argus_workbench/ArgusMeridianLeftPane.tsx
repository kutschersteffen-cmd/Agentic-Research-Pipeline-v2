import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { companiesSummary } from "../../lib/argusStart";
import { isActive, newestFirst } from "../../lib/runTrace";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
import type { ScreenDotState } from "../../lib/workbenchGuidance";
import type { ArgusDraft, RunManifest } from "../../types";
import { DotStepper } from "../workbench/DotStepper";
import { flowSteps } from "../workbench/FlowStepList";

interface Props {
  hash: string;
  search: string;
  runs: RunManifest[];
  drafts: ArgusDraft[];
  inboxCount: number;
  selectValue: string;
  onSelectContext: (value: string) => void;
  flowsFetching?: boolean;
  statusDots: Record<string, ScreenDotState>;
  onPick: () => void;
}

const ALL_HREFS = [
  "#/argus",
  "#/argus/new",
  "#/argus/glasbox",
  "#/argus/review",
  "#/argus/runs",
  "#/argus/inspector",
  "#/argus/desk",
  "#/argus/docs",
];

const DONE_WHEN: Record<string, string> = {
  "#/argus": "All scheduled extraction runs are healthy and open review items are resolved.",
  "#/argus/new": "Universe mapped, filings ready, trial hits verified, and run launched to Glasbox.",
  "#/argus/glasbox": "Every company finishes all 5 extraction stages without unresolved failures.",
  "#/argus/review": "Every flagged value is verified against its source excerpt and approved or overridden.",
  "#/argus/runs": "Historical runs audited and spend/completion metrics verified.",
  "#/argus/inspector": "Model prompts, retrieval chunks, and retries inspected for accuracy.",
  "#/argus/desk": "Research questions answered with grounded filing citations.",
  "#/argus/docs": "Required filings parsed, cached, and ready for extraction.",
};

/** Zone 1 — Reference Prototype B (arpv2_workbench_v2.html) Left Process Pane (228px default, `.wb-list` compatible). */
export function ArgusMeridianLeftPane({
  hash,
  search,
  runs,
  drafts,
  inboxCount,
  selectValue,
  onSelectContext,
  flowsFetching = false,
  statusDots,
  onPick,
}: Props) {
  const [extractionOpen, setExtractionOpen] = useState(true);
  const studies = runs.filter((r) => r.run_type === "extraction"); // a study is an extraction run, not a theme or RFP run
  const [glasboxOpen, setGlasboxOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);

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
  const latestDraftId = drafts[0]?.flow_id ?? null;
  const activeCount = runs.filter((r) => isActive(r)).length;
  const doneCount = runs.filter((r) => r.status === "completed").length;
  const failedCount = runs.filter((r) => r.status === "failed").length;
  const selectedRun = new URLSearchParams(search).get("run");
  const sortedRuns = [...runs].sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b)).slice(0, 5);

  const EXT_STEPS: [string, string, string, string][] = [
    ["1", "1. Universe & Identity", "Companies & indices", "1"],
    ["2", "2. Filings & XBRL", "Coverage & uploads", "1"],
    ["3", "3. Profile", "Fields & model rules", "3"],
    ["4", "4. Launch & Schedule", "Pre-flight check", "check"],
  ];

  const rows: {
    href: string;
    label: string;
    meta: string;
    dot: string;
    expandable?: "extraction" | "glasbox" | "review";
  }[] = [
    {
      href: "#/argus",
      label: "Overview",
      meta: `${runs.length} runs · ${activeCount} live`,
      dot: statusDots["#/argus"] ?? (activeCount > 0 ? "run" : "done"),
    },
    {
      href: "#/argus/new",
      label: "Extraction",
      meta: drafts.length > 0 ? `4 steps · ${drafts.length} draft${drafts.length === 1 ? "" : "s"}` : "4 steps · New study",
      dot: statusDots["#/argus/new"] ?? (isFlowRoute ? "run" : "idle"),
      expandable: "extraction",
    },
    {
      href: "#/argus/glasbox",
      label: "Glasbox",
      meta: `${doneCount}/${runs.length} done${failedCount > 0 ? ` · ${failedCount} failed` : ""}`,
      dot: statusDots["#/argus/glasbox"] ?? (failedCount > 0 ? "fail" : activeCount > 0 ? "run" : "idle"),
      expandable: "glasbox",
    },
    {
      href: "#/argus/review",
      label: "Review",
      meta: `${inboxCount} open`,
      dot: statusDots["#/argus/review"] ?? (inboxCount > 0 ? "warn" : "done"),
      expandable: "review",
    },
    {
      href: "#/argus/runs",
      label: "Run history",
      meta: `${runs.length} runs · ${activeCount} live`,
      dot: statusDots["#/argus/runs"] ?? "idle",
    },
    {
      href: "#/argus/inspector",
      label: "Inspector",
      meta: "Model calls & spans",
      dot: statusDots["#/argus/inspector"] ?? "idle",
    },
    {
      href: "#/argus/desk",
      label: "Research Desk",
      meta: "Cited Q&A · SSE",
      dot: statusDots["#/argus/desk"] ?? "idle",
    },
    {
      href: "#/argus/docs",
      label: "Docs page",
      meta: "Parsed filings",
      dot: statusDots["#/argus/docs"] ?? "idle",
    },
  ];

  const isExpanded = (key?: "extraction" | "glasbox" | "review") =>
    key === "extraction" ? extractionOpen : key === "glasbox" ? glasboxOpen : key === "review" ? reviewOpen : false;

  const toggleExpand = (key: "extraction" | "glasbox" | "review") => {
    if (key === "extraction") setExtractionOpen((v) => !v);
    else if (key === "glasbox") setGlasboxOpen((v) => !v);
    else setReviewOpen((v) => !v);
  };

  return (
    <aside
      className="wb-list ag-pd-left"
      aria-label="Argus View"
      onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}
    >
      <div className="ag-pd-pane-head">
        <h2>Argus View</h2>
        <span className={`mono ag-pd-live${activeCount > 0 ? " on" : ""}`}>
          {activeCount > 0 ? "Live" : "Ready"}
        </span>
      </div>

      <div className="ag-pd-study-box">
        <label className="ag-pd-study-lbl" htmlFor="ag-active-study">Active study</label>
        <select
          id="ag-active-study"
          className="ag-pd-select"
          aria-label="Switch active Argus study or run"
          value={selectValue}
          onChange={(e) => onSelectContext(e.target.value)}
        >
          {studies.length === 0 && drafts.length === 0 && <option value="">No active study</option>}
          {studies.length > 0 && (
            <optgroup label="Extraction runs">
              {/* the newest 20, and the one the address names even when it is older */}
              {studies.filter((r, i) => i < 20 || selectValue === `run:${r.run_id}`).map((r) => (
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
      </div>

      <nav className="ag-pd-nav-body" aria-label="Argus View screens">
        <ul className="ag-pd-proc-list">
          {rows.map((row) => {
            const active = here === row.href;
            const open = isExpanded(row.expandable);
            return (
              <li key={row.href}>
                <div className={`ag-scr-row-wrap${active ? " on" : ""}`}>
                  <div
                    className="ag-proc-step"
                    onClick={(e) => {
                      if ((e.target as HTMLElement).closest("a")) return;
                      window.location.hash = row.href;
                      onPick();
                    }}
                  >
                    <span className={`ag-step-dot ${row.dot}`} aria-hidden="true" />
                    <span className="ag-step-main">
                      <a
                        className="ag-step-title"
                        href={row.href}
                        aria-current={active ? "page" : undefined}
                      >
                        {row.label}
                      </a>
                      <span className="ag-step-meta">{row.meta}</span>
                    </span>
                  </div>
                  {row.expandable && (
                    <button
                      type="button"
                      className="ag-scr-chev"
                      aria-label={`${open ? "Collapse" : "Expand"} ${row.label}`}
                      aria-expanded={open}
                      onClick={() => toggleExpand(row.expandable!)}
                    >
                      {open ? "▾" : "▸"}
                    </button>
                  )}
                </div>

                {row.expandable === "extraction" && open && (
                  <div className="ag-ext-tree">
                    {isFlowRoute ? (
                      <DotStepper steps={flowSteps(flowId, third, flowQuery.data?.run_id ?? null)} />
                    ) : (
                      EXT_STEPS.map(([num, title, meta, stepSeg]) => (
                        <button
                          key={num}
                          type="button"
                          className="ag-ext-step"
                          onClick={() => {
                            window.location.hash = latestDraftId
                              ? `#/argus/${encodeURIComponent(latestDraftId)}/${stepSeg}`
                              : "#/argus/new";
                            onPick();
                          }}
                        >
                          <span className="ag-ext-node" aria-hidden="true">{num}</span>
                          <span className="ag-step-main">
                            <span className="ag-step-title">{title}</span>
                            <span className="ag-step-meta">{meta}</span>
                          </span>
                        </button>
                      ))
                    )}
                  </div>
                )}

                {row.expandable === "glasbox" && open && (
                  <div className="ag-sub-tree">
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/glasbox"; onPick(); }}>
                      <span className="ag-step-dot" aria-hidden="true" />All ({runs.length})
                    </button>
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/glasbox"; onPick(); }}>
                      <span className="ag-step-dot run" aria-hidden="true" />Running ({activeCount})
                    </button>
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/glasbox"; onPick(); }}>
                      <span className="ag-step-dot fail" aria-hidden="true" />Failed ({failedCount})
                    </button>
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/glasbox"; onPick(); }}>
                      <span className="ag-step-dot done" aria-hidden="true" />Done ({doneCount})
                    </button>
                  </div>
                )}

                {row.expandable === "review" && open && (
                  <div className="ag-sub-tree">
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/review"; onPick(); }}>
                      <span className="ag-step-dot warn" aria-hidden="true" />Open ({inboxCount})
                    </button>
                    <button type="button" className="ag-sub-item" onClick={() => { window.location.hash = "#/argus/review"; onPick(); }}>
                      <span className="ag-step-dot" aria-hidden="true" />All items
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>

        {isOverview && sortedRuns.length > 0 && (
          <div className="ag-pd-nav-sec">
            <div className="ag-pd-nav-lbl">Recent runs</div>
            <ul className="ag-pd-mini-list">
              {sortedRuns.map((r) => {
                const st = r.status === "running" ? "run" : r.status === "failed" ? "fail" : r.status === "completed" ? "done" : "warn";
                return (
                  <li key={r.run_id}>
                    <a
                      className={`ag-mini-link${selectedRun === r.run_id ? " on" : ""}`}
                      href={`#/argus?run=${encodeURIComponent(r.run_id)}`}
                      aria-current={selectedRun === r.run_id ? "true" : undefined}
                    >
                      <span className={`ag-step-dot ${st}`} aria-hidden="true" />
                      <span className="mono">{r.run_id}</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {isOverview && drafts.length > 0 && !flowsFetching && (
          <div className="ag-pd-nav-sec">
            <div className="ag-pd-nav-lbl">In setup</div>
            <ul className="ag-pd-mini-list">
              {drafts.slice(0, 5).map((d) => (
                <li key={d.flow_id}>
                  <a className="ag-mini-link" href={`#/argus/${encodeURIComponent(d.flow_id)}/1`}>
                    <span className="ag-step-dot warn" aria-hidden="true" />
                    <span>{d.companies.length > 0 ? companiesSummary(d.companies.map((c) => c.name)) : "New extraction"}</span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>

      <div className="ag-done-when">
        <strong>Done when</strong>
        {(here && DONE_WHEN[here]) ?? DONE_WHEN["#/argus"]}
      </div>
    </aside>
  );
}
