import { useState } from "react";
import { isActive, runPercent } from "../../lib/runTrace";
import { runTypeLabel, when } from "../../lib/runs";
import type { ArgusDraft, RunManifest } from "../../types";

type RightTab = "summary" | "pipeline" | "audit";

interface Props {
  runs: RunManifest[];
  drafts: ArgusDraft[];
  activeRun: RunManifest | null;
  inboxCount: number;
  role: string;
  onClose?: () => void;
}

const PIPELINE_STAGES: [string, string, string][] = [
  ["01", "Read", "Docling · Hybrid OCR"],
  ["02", "Find", "Vector + BM25 → Rerank"],
  ["03", "Extract", "Gemini · Claude"],
  ["04", "Check", "Cross-Model Verify"],
  ["05", "Combine", "Adjudicate & Commit"],
];

/** Zone 3 — Reference Prototype B (arpv2_workbench_v2.html) Right Evidence / Context Pane (340px default, resizable). */
export function ArgusMeridianRightPane({ runs, drafts, activeRun, inboxCount, role, onClose }: Props) {
  const [tab, setTab] = useState<RightTab>("summary");

  const activeRuns = runs.filter((r) => isActive(r)).length;
  const completedRuns = runs.filter((r) => r.status === "completed").length;
  const failedRuns = runs.filter((r) => r.status === "failed").length;
  const pct = activeRun ? runPercent(activeRun) : 0;

  return (
    <aside className="ag-pd-right" aria-label="Argus View context inspector">
      <div className="ag-pd-right-head">
        <h3>{tab === "summary" ? "Live context" : tab === "pipeline" ? "Pipeline" : "Audit"}</h3>
        <div className="ag-pd-rtabs" role="tablist" aria-label="Inspector view">
          {(["summary", "pipeline", "audit"] as RightTab[]).map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={`ag-pd-rtab${tab === id ? " on" : ""}`}
              onClick={() => setTab(id)}
            >
              {id === "summary" ? "Summary" : id === "pipeline" ? "Pipeline" : "Audit"}
            </button>
          ))}
          {onClose && (
            <button
              type="button"
              className="ag-pd-rtab"
              aria-label="Hide context pane"
              title="Hide context pane"
              onClick={onClose}
            >
              ×
            </button>
          )}
        </div>
      </div>

      <div className="ag-pd-right-body">
        {tab === "summary" && (
          <>
            <div className="ag-paper">
              <div className="ag-paper-meta">
                <span>{activeRun ? activeRun.run_id : "Active Study"}</span>
                <span>{activeRun ? `${pct}% complete` : `${drafts.length} drafts`}</span>
              </div>
              {activeRun ? (
                <span>
                  {runTypeLabel(activeRun.run_type)} across <mark>{activeRun.company_count} companies</mark> ·{" "}
                  {activeRun.completed_count} completed, {activeRun.failed_count} failed.
                </span>
              ) : (
                <span>
                  Select a study or launch a new extraction to stream <mark>grounded evidence</mark> and live Glasbox telemetry here.
                </span>
              )}
            </div>

            <div className="ag-kv">
              <div className="ag-kv-row">
                <span className="ag-kv-k">Active Run</span>
                <span className="ag-kv-v mono">{activeRun ? activeRun.run_id : "None selected"}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Status</span>
                <span className="ag-kv-v mono">{activeRun ? activeRun.status.replace(/_/g, " ") : "Ready"}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Extraction Runs</span>
                <span className="ag-kv-v mono">{runs.length}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Running Now</span>
                <span className="ag-kv-v mono">{activeRuns}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Completed / Failed</span>
                <span className="ag-kv-v mono">{completedRuns} / {failedRuns}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Open Review</span>
                <span className="ag-kv-v mono">{inboxCount}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Saved Drafts</span>
                <span className="ag-kv-v mono">{drafts.length}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Reviewer Role</span>
                <span className="ag-kv-v mono">{role}</span>
              </div>
            </div>

            <div className="ag-pd-right-pad">
              <div className="ag-pd-sec-lbl">Quick actions</div>
              <div className="ag-pd-quick">
                <a href="#/argus/new">
                  <span>Start New Extraction</span>
                  <span className="mono dim">→</span>
                </a>
                <a href={activeRun ? `#/argus/glasbox/${encodeURIComponent(activeRun.run_id)}` : "#/argus/glasbox"}>
                  <span>Open Glasbox Pipeline</span>
                  <span className="mono dim">→</span>
                </a>
                <a href={activeRun ? `#/argus/review/${encodeURIComponent(activeRun.run_id)}` : "#/argus/review"}>
                  <span>Evidence Review Queue</span>
                  <span className="mono dim">{inboxCount}</span>
                </a>
                <a href={activeRun ? `#/argus/inspector/${encodeURIComponent(activeRun.run_id)}` : "#/argus/inspector"}>
                  <span>Model Call Inspector</span>
                  <span className="mono dim">→</span>
                </a>
              </div>
            </div>
          </>
        )}

        {tab === "pipeline" && (
          <div className="ag-pd-right-pad">
            <div className="ag-pd-sec-lbl">5-stage extraction engine</div>
            <ul className="ag-pd-stage-list">
              {PIPELINE_STAGES.map(([num, title, tech]) => {
                const st = !activeRun
                  ? "idle"
                  : activeRun.status === "completed"
                    ? "done"
                    : activeRun.status === "failed"
                      ? "fail"
                      : "run";
                return (
                  <li key={num} className="ag-pd-stage-row">
                    <span className="name">
                      <span className={`ag-step-dot ${st}`} aria-hidden="true" />
                      <span className="mono dim">{num}</span>
                      <span>{title}</span>
                    </span>
                    <span className="mono dim">{tech}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {tab === "audit" && (
          <div className="ag-pd-right-pad">
            <div className="ag-pd-sec-lbl">Recent audit log</div>
            {runs.length === 0 ? (
              <p className="dim" style={{ margin: 0, fontSize: 12 }}>No runs recorded yet.</p>
            ) : (
              <ul className="ag-pd-audit-list">
                {runs.slice(0, 8).map((r) => (
                  <li key={r.run_id} className="ag-pd-audit-row">
                    <div className="ag-pd-audit-top">
                      <a href={`#/argus/run/${encodeURIComponent(r.run_id)}`} className="mono">{r.run_id}</a>
                      <span className="mono dim">{r.status.replace(/_/g, " ")}</span>
                    </div>
                    <div className="mono dim" style={{ fontSize: 11 }}>
                      {runTypeLabel(r.run_type)} · {r.completed_count + r.failed_count}/{r.company_count} ({runPercent(r)}%) · {when(r.created_at)}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
