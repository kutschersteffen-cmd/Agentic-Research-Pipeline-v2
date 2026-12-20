import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryKeys } from "../../lib/queryClient";
import { isActive, runPercent, STAGES, type RunProgress, type Stage } from "../../lib/runTrace";
import { runTypeLabel, when } from "../../lib/runs";
import type { ArgusDraft, RunManifest } from "../../types";

type RightTab = "summary" | "pipeline" | "audit";

interface Props {
  hash?: string;
  runs: RunManifest[];
  drafts: ArgusDraft[];
  activeRun: RunManifest | null;
  inboxCount: number;
  role: string;
  onClose?: () => void;
  /** The grip on the pane's left edge. */
  grip?: ReactNode;
}

const PIPELINE_STAGES: [Stage, string, string, string][] = [
  ["read", "01", "Read", "Docling · Hybrid OCR"],
  ["find", "02", "Find", "Vector + BM25 → Rerank"],
  ["extract", "03", "Extract", "Gemini · Claude"],
  ["check", "04", "Check", "Cross-Model Verify"],
  ["combine", "05", "Combine", "Adjudicate & Commit"],
];

function avgStageSec(progress: RunProgress | undefined, stage: Stage): number | null {
  const durations: number[] = [];
  for (const c of progress?.companies ?? []) {
    const sp = c.stages[stage];
    if (!sp?.started_at) continue;
    const s = new Date(sp.started_at).getTime();
    const e = sp.ended_at ? new Date(sp.ended_at).getTime() : Date.now();
    if (!Number.isNaN(s) && !Number.isNaN(e) && e >= s) durations.push((e - s) / 1000);
  }
  if (durations.length === 0) return null;
  return durations.reduce((a, b) => a + b, 0) / durations.length;
}

/** Zone 3 — Reference Prototype B (arpv2_workbench_v2.html) Right Evidence / Context Pane (340px default, resizable).
 * Adapts contextually: Glasbox displays live Stage Timing Waterfall + Completed landing list;
 * Review displays docked Evidence & Decision box + source viewer guide. */
export function ArgusMeridianRightPane({ hash = "", runs, drafts, activeRun, inboxCount, role, onClose, grip }: Props) {
  const isGlasbox = /^#\/argus\/glasbox/.test(hash);
  const isReview = /^#\/argus\/review/.test(hash);
  const [tab, setTab] = useState<RightTab>(isGlasbox ? "pipeline" : "summary");

  useEffect(() => {
    if (isGlasbox) setTab("pipeline");
    else if (isReview) setTab("summary");
  }, [isGlasbox, isReview]);

  const progressQuery = useQuery({
    queryKey: activeRun ? queryKeys.runProgress(activeRun.run_id) : ["runProgress", "none"],
    queryFn: () => api.getRunProgress(activeRun!.run_id) as Promise<RunProgress>,
    enabled: Boolean(activeRun) && (tab === "pipeline" || isGlasbox),
    retry: false,
  });

  const companies = useMemo(() => progressQuery.data?.companies ?? [], [progressQuery.data]);
  const completedCompanies = useMemo(
    () => companies.filter((c) => STAGES.every((s) => c.stages[s]?.status === "done" || c.stages[s]?.status === "skipped")),
    [companies],
  );

  const stageMetrics = useMemo(() => {
    const raw = PIPELINE_STAGES.map(([stage, num, title, tech]) => {
      const statuses = companies.map((c) => c.stages[stage]?.status ?? "not_reached");
      const done = statuses.filter((s) => s === "done" || s === "skipped").length;
      const failed = statuses.filter((s) => s === "failed").length;
      const running = statuses.filter((s) => s === "running").length;
      const tone = failed > 0 ? "fail" : running > 0 ? "run" : companies.length > 0 && done === companies.length ? "done" : "idle";
      const sec = avgStageSec(progressQuery.data, stage);
      return { stage, num, title, tech, done, total: companies.length, failed, running, tone, sec };
    });
    const maxSec = Math.max(1, ...raw.map((r) => r.sec ?? 0));
    return raw.map((r) => ({
      ...r,
      pct: r.sec != null ? Math.max(8, Math.round((r.sec / maxSec) * 100)) : r.total > 0 ? Math.round((r.done / r.total) * 100) : 0,
    }));
  }, [companies, progressQuery.data]);

  const activeRuns = runs.filter((r) => isActive(r)).length;
  const completedRuns = runs.filter((r) => r.status === "completed").length;
  const failedRuns = runs.filter((r) => r.status === "failed").length;
  const pct = activeRun ? runPercent(activeRun) : 0;

  const heading = tab === "pipeline"
    ? (isGlasbox ? "Stage waterfall" : "Pipeline")
    : tab === "audit"
      ? "Audit"
      : isReview
        ? "Evidence & decision"
        : "Live context";

  return (
    <aside className="ag-pd-right" aria-label="Live context inspector">
      {grip}
      <div className="ag-pd-right-head">
        <h3>{heading}</h3>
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
        {tab === "summary" && isReview && (
          <>
            <div className={`ag-decision-box${inboxCount === 0 ? " decided" : ""}`} data-testid="review-decision-box">
              <h3>{inboxCount > 0 ? `${inboxCount} item${inboxCount === 1 ? "" : "s"} awaiting decision` : "Queue clear"}</h3>
              <p>
                {inboxCount > 0
                  ? "Select any row in the Review table to inspect its highlighted source excerpt and approve, override, or reject."
                  : "All extracted items for the active filter have been reviewed."}
              </p>
              <div className="ag-key-hints mono">
                <span><b>A</b> Approve</span>
                <span><b>E</b> Override</span>
                <span><b>R</b> Reject</span>
                <span><b>↑↓</b> Move</span>
              </div>
            </div>

            <div className="ag-paper">
              <div className="ag-paper-meta">
                <span>Source Document Viewer</span>
                <span>Zoom · Full PDF · ↗</span>
              </div>
              <span>
                Click any extracted value to open its <mark>highlighted filing passage</mark>, step between cited pages, zoom in/out, or open the full PDF in a new window.
              </span>
            </div>

            <div className="ag-kv">
              <div className="ag-kv-row">
                <span className="ag-kv-k">Open Review</span>
                <span className="ag-kv-v mono">{inboxCount}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Active Run</span>
                <span className="ag-kv-v mono">{activeRun ? activeRun.run_id : "All runs"}</span>
              </div>
              <div className="ag-kv-row">
                <span className="ag-kv-k">Reviewer Role</span>
                <span className="ag-kv-v mono">{role}</span>
              </div>
            </div>
          </>
        )}

        {tab === "summary" && !isReview && (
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
            <div className="ag-pd-sec-lbl">5-stage extraction engine · timing waterfall</div>
            <ul className="ag-wf-list" data-testid="glasbox-waterfall">
              {stageMetrics.map((m) => (
                <li key={m.num} className="ag-wf-row">
                  <div className="ag-wf-top">
                    <span className="name">
                      <span className={`ag-step-dot ${m.tone}`} aria-hidden="true" />
                      <span className="mono dim">{m.num}</span>
                      <span>{m.title}</span>
                    </span>
                    <span className="mono dim">
                      {m.sec != null ? `${m.sec.toFixed(1)}s` : `${m.done}/${m.total}`}
                    </span>
                  </div>
                  <div className="ag-wf-bar-bg">
                    <div className={`ag-wf-bar ${m.tone}`} style={{ width: `${m.pct}%` }} />
                  </div>
                  <div className="ag-wf-sub mono">
                    <span>{m.tech}</span>
                    <span>{m.failed > 0 ? `${m.failed} failed` : m.running > 0 ? `${m.running} active` : `${m.done}/${m.total} done`}</span>
                  </div>
                </li>
              ))}
            </ul>

            <div className="ag-pd-sec-lbl" style={{ marginTop: 14 }}>
              Completed companies ({completedCompanies.length})
            </div>
            {completedCompanies.length === 0 ? (
              <p className="dim" style={{ margin: "0 0 10px", fontSize: 12 }}>
                Companies that finish all 5 stages land here ready for Review.
              </p>
            ) : (
              <ul className="ag-done-list">
                {completedCompanies.slice(0, 8).map((c) => (
                  <li key={c.company_id}>
                    <span className="ag-step-dot done" aria-hidden="true" />
                    <span>{c.name}</span>
                    <span className="mono dim">done</span>
                  </li>
                ))}
              </ul>
            )}
            <a
              className="ag-pd-cta"
              href={activeRun ? `#/argus/review/${encodeURIComponent(activeRun.run_id)}` : "#/argus/review"}
            >
              Open completed in Review →
            </a>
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
