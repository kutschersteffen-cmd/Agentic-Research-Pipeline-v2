import { useState } from "react";
import { runTypeLabel, when } from "../../lib/runs";
import { isActive, runPercent } from "../../lib/runTrace";
import type { ArgusDraft, RunManifest } from "../../types";

export type ArgusRightTab = "summary" | "pipeline" | "audit";

const PIPELINE_STAGES = [
  { id: "01", label: "Read", detail: "Docling · Hybrid OCR" },
  { id: "02", label: "Find", detail: "Vector + BM25 → Rerank" },
  { id: "03", label: "Extract", detail: "Gemini · Claude" },
  { id: "04", label: "Check", detail: "Cross-Model Verify" },
  { id: "05", label: "Combine", detail: "Adjudicate & Commit" },
] as const;

interface Props {
  runs: RunManifest[];
  drafts: ArgusDraft[];
  activeRun: RunManifest | null;
  inboxCount: number;
  role: string;
}

/** Zone 3 — Docked 340px Meridian Right Inspector Panel (Summary | Pipeline | Audit), matching Theme Lab #683. */
export function ArgusMeridianRightPane({ runs, drafts, activeRun, inboxCount, role }: Props) {
  const [tab, setTab] = useState<ArgusRightTab>("summary");

  const extRuns = runs.filter((r) => r.run_type === "extraction");
  const runningCount = runs.filter((r) => isActive(r)).length;
  const failedCount = runs.filter((r) => r.status === "failed").length;
  const completedCount = runs.filter((r) => r.status === "completed").length;

  const statusTone = !activeRun
    ? "idle"
    : activeRun.status === "running"
      ? "run"
      : activeRun.status === "failed"
        ? "fail"
        : activeRun.status === "completed"
          ? "done"
          : "warn";

  return (
    <aside className="ag-pd-right" aria-label="Argus inspector panel">
      <div className="ag-pd-right-head">
        <h3>{tab === "summary" ? "SUMMARY" : tab === "pipeline" ? "PIPELINE" : "AUDIT"}</h3>
        <div className="ag-pd-rtabs" role="tablist" aria-label="Argus inspector tabs">
          {(["summary", "pipeline", "audit"] as ArgusRightTab[]).map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              className={`ag-pd-rtab${tab === t ? " on" : ""}`}
              onClick={() => setTab(t)}
            >
              {t === "summary" ? "Summary" : t === "pipeline" ? "Pipeline" : "Audit"}
            </button>
          ))}
        </div>
      </div>

      <div className="ag-pd-right-body">
        {tab === "summary" && (
          <>
            <div>
              <div className="ag-pd-sec-lbl">Active Scope</div>
              <div className="ag-pd-kv">
                <span>Active Run</span>
                <span className="val mono">{activeRun ? activeRun.run_id : "None selected"}</span>
              </div>
              <div className="ag-pd-kv">
                <span>Status</span>
                <span className="val">
                  <span className={`ag-pd-pill ${statusTone}`}>
                    {activeRun ? activeRun.status.replace(/_/g, " ") : "Ready"}
                  </span>
                </span>
              </div>
              <div className="ag-pd-kv">
                <span>Extraction Runs</span>
                <span className="val mono">{extRuns.length}</span>
              </div>
              <div className="ag-pd-kv">
                <span>Running Now</span>
                <span className="val mono">{runningCount}</span>
              </div>
              <div className="ag-pd-kv">
                <span>Completed / Failed</span>
                <span className="val mono">{completedCount} / {failedCount}</span>
              </div>
              <div className="ag-pd-kv">
                <span>Pending Review</span>
                <span className="val">
                  <span className={`ag-pd-pill ${inboxCount > 0 ? "warn" : "done"}`}>{inboxCount}</span>
                </span>
              </div>
              <div className="ag-pd-kv">
                <span>Saved Drafts</span>
                <span className="val mono">{drafts.length}</span>
              </div>
              <div className="ag-pd-kv">
                <span>Reviewer Role</span>
                <span className="val mono">{role}</span>
              </div>
            </div>

            <div>
              <div className="ag-pd-sec-lbl">Quick Actions</div>
              <div className="ag-pd-quick">
                <a href="#/argus/glasbox">
                  <span>Open Glasbox Pipeline</span>
                  <span className="mono dim">→</span>
                </a>
                <a href="#/argus/review">
                  <span>Evidence Review Queue</span>
                  <span className="mono dim">{inboxCount}</span>
                </a>
                <a href="#/argus/inspector">
                  <span>Model Call Inspector</span>
                  <span className="mono dim">→</span>
                </a>
                <a href="#/argus/settings">
                  <span>Profiles &amp; Model Presets</span>
                  <span className="mono dim">→</span>
                </a>
              </div>
            </div>
          </>
        )}

        {tab === "pipeline" && (
          <div>
            <div className="ag-pd-sec-lbl">5-Stage Extraction Engine</div>
            <ul className="ag-pd-stage-list">
              {PIPELINE_STAGES.map((st) => {
                const dot = activeRun?.status === "completed"
                  ? "done"
                  : activeRun?.status === "failed"
                    ? "fail"
                    : activeRun?.status === "running"
                      ? "run"
                      : "idle";
                return (
                  <li key={st.id} className="ag-pd-stage-row">
                    <span className="name">
                      <span className={`ag-pd-dot ${dot}`} aria-hidden="true" />
                      <span className="mono dim">{st.id}</span>
                      <span>{st.label}</span>
                    </span>
                    <span className="mono dim">{st.detail}</span>
                  </li>
                );
              })}
            </ul>
            {activeRun && (
              <div style={{ marginTop: 12 }}>
                <div className="ag-pd-kv">
                  <span>Progress</span>
                  <span className="val mono">
                    {activeRun.completed_count + activeRun.failed_count}/{activeRun.company_count} · {runPercent(activeRun)}%
                  </span>
                </div>
                <div className="ag-pd-quick" style={{ marginTop: 10 }}>
                  <a href={`#/argus/glasbox/${encodeURIComponent(activeRun.run_id)}`}>
                    <span>Inspect in Glasbox</span>
                    <span className="mono dim">→</span>
                  </a>
                  <a href={`#/argus/run/${encodeURIComponent(activeRun.run_id)}`}>
                    <span>Open Run Results</span>
                    <span className="mono dim">→</span>
                  </a>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "audit" && (
          <div>
            <div className="ag-pd-sec-lbl">Recent Run Activity</div>
            {runs.length === 0 ? (
              <p className="dim">No extraction runs recorded yet. Start an extraction to populate the audit trail.</p>
            ) : (
              <ul className="ag-pd-audit-list">
                {runs.slice(0, 12).map((r) => (
                  <li key={r.run_id} className="ag-pd-audit-row">
                    <div className="ag-pd-audit-top">
                      <a href={`#/argus/run/${encodeURIComponent(r.run_id)}`} className="mono">{r.run_id}</a>
                      <span className={`ag-pd-pill ${r.status === "completed" ? "done" : r.status === "failed" ? "fail" : r.status === "running" ? "run" : "warn"}`}>
                        {r.status.replace(/_/g, " ")}
                      </span>
                    </div>
                    <div className="dim">
                      {runTypeLabel(r.run_type)} · {r.completed_count}/{r.company_count} companies · {when(r.created_at)}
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
