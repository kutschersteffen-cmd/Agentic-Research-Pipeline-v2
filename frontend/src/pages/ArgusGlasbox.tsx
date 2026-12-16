import { useContext, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { ARGUS_RUN_TYPES, label } from "../lib/argusStart";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { queryKeys } from "../lib/queryClient";
import { STAGE_LABEL, STAGES, isActive, pickRun, type CompanyProgress, type RunProgress, type Stage, type StageStatus } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { POLL_MS } from "../lib/useArgusRun";
import { useResume } from "../lib/useResume";
import "../styles/argusGlasbox.css";

export type GlasboxMode = "flow" | "kanban";

export interface GlasboxBuckets {
  waiting: CompanyProgress[];
  byStage: Record<Stage, CompanyProgress[]>;
  done: CompanyProgress[];
}

/** Determine which stage a company currently occupies, or whether it is waiting / done. */
export function companyPlacement(c: CompanyProgress): "waiting" | "done" | Stage {
  const statuses = STAGES.map((s) => c.stages[s]?.status ?? "not_reached");
  if (statuses.every((st) => st === "not_reached")) return "waiting";
  if (statuses.every((st) => st === "done" || st === "skipped")) return "done";
  const activeIdx = statuses.findIndex((st) => st === "running" || st === "failed");
  if (activeIdx >= 0) return STAGES[activeIdx];
  const nextIdx = statuses.findIndex((st) => st === "not_reached");
  return nextIdx >= 0 ? STAGES[nextIdx] : "combine";
}

export function classifyCompanies(companies: CompanyProgress[]): GlasboxBuckets {
  const waiting: CompanyProgress[] = [];
  const done: CompanyProgress[] = [];
  const byStage: Record<Stage, CompanyProgress[]> = { read: [], find: [], extract: [], check: [], combine: [] };
  for (const c of companies) {
    const place = companyPlacement(c);
    if (place === "waiting") waiting.push(c);
    else if (place === "done") done.push(c);
    else byStage[place].push(c);
  }
  return { waiting, byStage, done };
}

function stageNodeState(companies: CompanyProgress[], stage: Stage): "active" | "failed" | "done" | "idle" {
  const statuses = companies.map((c) => c.stages[stage]?.status ?? "not_reached");
  if (statuses.some((s) => s === "failed")) return "failed";
  if (statuses.some((s) => s === "running")) return "active";
  if (companies.length > 0 && statuses.every((s) => s === "done" || s === "skipped")) return "done";
  return "idle";
}

function fieldMeta(c: CompanyProgress, stage: Stage): string {
  const sp = c.stages[stage];
  if (!sp) return "";
  if (sp.status === "failed") return sp.error ? `Failed: ${sp.error}` : "Failed";
  if (sp.total_fields != null && sp.total_fields > 0) return `${sp.done_fields}/${sp.total_fields} fields`;
  if (c.percent != null) return `${Math.round(c.percent)}%`;
  return sp.status === "running" ? "Running" : "";
}

function stageBadge(status: StageStatus): string {
  if (status === "done") return "Done";
  if (status === "running") return "Running";
  if (status === "failed") return "Failed";
  if (status === "skipped") return "Skipped";
  return "Waiting";
}

/** `#/argus/glasbox[/<runId>]`: 3-panel live extraction glassbox (Waiting stack -> top-down glowing flow chart -> Done panel)
 * with toggleable Kanban board mode, per-company/stage details in the Context Panel, and one-click run restart. */
export function ArgusGlasbox({ runId }: { runId: string | null }) {
  const [mode, setMode] = useState<GlasboxMode>("flow");
  const [pickedRunId, setPickedRunId] = useState<string | null>(runId);
  const [selected, setSelected] = useState<{ kind: "company"; id: string } | { kind: "stage"; stage: Stage } | null>(null);
  const showPanel = useContext(PanelShowContext);
  const { busyId, error: resumeError, resume } = useResume();

  const runsQuery = useQuery(runListQuery);
  const argusRuns = useMemo(() => (runsQuery.data ?? []).filter((r) => ARGUS_RUN_TYPES.includes(r.run_type)), [runsQuery.data]);
  const activeRun = useMemo(() => {
    const target = runId ?? pickedRunId;
    if (target) return argusRuns.find((r) => r.run_id === target) ?? null;
    return pickRun(argusRuns);
  }, [argusRuns, runId, pickedRunId]);

  const currentRunId = activeRun?.run_id ?? runId ?? null;
  const running = isActive(activeRun ?? undefined);

  const progressQuery = useQuery({
    queryKey: currentRunId ? queryKeys.runProgress(currentRunId) : ["runProgress", "none"],
    queryFn: () => api.getRunProgress(currentRunId!) as Promise<RunProgress>,
    enabled: Boolean(currentRunId),
    refetchInterval: running ? POLL_MS : false,
  });

  const companies = progressQuery.data?.companies ?? [];
  const buckets = useMemo(() => classifyCompanies(companies), [companies]);
  const hasFailure = activeRun?.status === "failed" || companies.some((c) => STAGES.some((s) => c.stages[s]?.status === "failed"));

  const onRestart = () => {
    if (!currentRunId) return;
    void resume(currentRunId, async () => {
      await runsQuery.refetch();
      await progressQuery.refetch();
    });
  };

  const openCompany = (c: CompanyProgress) => {
    setSelected({ kind: "company", id: c.company_id });
    showPanel();
  };
  const openStage = (stage: Stage) => {
    setSelected({ kind: "stage", stage });
    showPanel();
  };

  const panelSelection = useMemo<PanelSelection | null>(() => {
    if (!selected || !currentRunId) return null;
    if (selected.kind === "company") {
      const c = companies.find((x) => x.company_id === selected.id);
      if (!c) return null;
      const failedStage = STAGES.find((s) => c.stages[s]?.status === "failed");
      return {
        title: c.name,
        detail: `${c.company_id}${c.percent != null ? ` · ${Math.round(c.percent)}%` : ""}`,
        clearOnEscape: () => setSelected(null),
        actions: (
          <div className="gb-panel-actions">
            {failedStage && (
              <button type="button" className="btn-primary" disabled={busyId === currentRunId} onClick={onRestart}>
                {busyId === currentRunId ? "Restarting…" : "Restart run"}
              </button>
            )}
            <a className="btn-ghost" href={`#/argus/inspector/${encodeURIComponent(currentRunId)}/${encodeURIComponent(c.company_id)}`}>Open in Inspector</a>
          </div>
        ),
        tabs: {},
        panes: [{
          id: "stages",
          label: "Stages",
          content: (
            <ul className="wb-lines">
              {STAGES.map((s) => {
                const sp = c.stages[s];
                return (
                  <li key={s}>
                    <strong>{STAGE_LABEL[s]}</strong>
                    <span className={`gb-st gb-st-${sp?.status ?? "not_reached"}`}>{stageBadge(sp?.status ?? "not_reached")}</span>
                    {sp?.total_fields != null && sp.total_fields > 0 && <span className="mono muted">{sp.done_fields}/{sp.total_fields} fields</span>}
                    {sp?.error && <span className="error-text">{sp.error}</span>}
                  </li>
                );
              })}
            </ul>
          ),
        }],
      };
    }
    const stage = selected.stage;
    const here = buckets.byStage[stage];
    const st = stageNodeState(companies, stage);
    return {
      title: `Stage · ${STAGE_LABEL[stage]}`,
      detail: `${here.length} active · ${companies.filter((c) => c.stages[stage]?.status === "done").length} done of ${companies.length}`,
      clearOnEscape: () => setSelected(null),
      actions: st === "failed" ? (
        <button type="button" className="btn-primary" disabled={busyId === currentRunId} onClick={onRestart}>
          {busyId === currentRunId ? "Restarting…" : "Restart run"}
        </button>
      ) : undefined,
      tabs: {},
      panes: [{
        id: "stage",
        label: "Stage",
        content: here.length === 0 ? <p className="muted">No companies currently in {STAGE_LABEL[stage]}.</p> : (
          <ul className="wb-lines">
            {here.map((c) => (
              <li key={c.company_id}>
                <button type="button" className="link-button" onClick={() => setSelected({ kind: "company", id: c.company_id })}>{c.name}</button>
                <span className="mono muted">{fieldMeta(c, stage)}</span>
              </li>
            ))}
          </ul>
        ),
      }],
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, currentRunId, companies, buckets, busyId]);

  useContextSelection(panelSelection);

  const renderCard = (c: CompanyProgress, stage?: Stage) => {
    const failed = stage ? c.stages[stage]?.status === "failed" : STAGES.some((s) => c.stages[s]?.status === "failed");
    const isRunning = stage ? c.stages[stage]?.status === "running" : false;
    const active = selected?.kind === "company" && selected.id === c.company_id;
    return (
      <button
        key={c.company_id}
        type="button"
        className={`gb-card${isRunning ? " gb-card-active" : ""}${failed ? " gb-card-failed" : ""}${active ? " gb-card-selected" : ""}`}
        aria-pressed={active}
        onClick={() => openCompany(c)}
      >
        <span className="gb-card-name">{c.name}</span>
        <span className="gb-card-meta mono">{stage ? fieldMeta(c, stage) : c.percent != null ? `${Math.round(c.percent)}%` : "Queued"}</span>
      </button>
    );
  };

  return (
    <section className="scr gb-page" data-testid="argus-glasbox">
      <ScreenHead screen="Argus View" crumbs="Glasbox" />

      <div className="gb-toolbar">
        <div className="gb-run-pick">
          <label htmlFor="gb-run-select" className="muted">Run</label>
          <select
            id="gb-run-select"
            aria-label="Select extraction run"
            value={currentRunId ?? ""}
            onChange={(e) => {
              const id = e.target.value || null;
              setPickedRunId(id);
              setSelected(null);
              if (id) window.location.hash = `#/argus/glasbox/${encodeURIComponent(id)}`;
            }}
          >
            {argusRuns.length === 0 && <option value="">No extraction runs</option>}
            {argusRuns.map((r) => (
              <option key={r.run_id} value={r.run_id}>{label(r)} ({r.status})</option>
            ))}
          </select>
        </div>

        <div className="gb-mode" role="group" aria-label="Glasbox view mode">
          <button type="button" aria-pressed={mode === "flow"} onClick={() => setMode("flow")}>Flow chart</button>
          <button type="button" aria-pressed={mode === "kanban"} onClick={() => setMode("kanban")}>Kanban</button>
        </div>

        <div className="gb-actions">
          {currentRunId && (hasFailure || activeRun?.status === "cancelled") && (
            <button type="button" className="btn-primary" disabled={busyId === currentRunId} onClick={onRestart}>
              {busyId === currentRunId ? "Restarting…" : "Restart run"}
            </button>
          )}
          {currentRunId && <a className="btn-ghost" href={`#/argus/run/${encodeURIComponent(currentRunId)}`}>Run results</a>}
          <a className="btn-ghost" href="#/argus/new">New extraction</a>
        </div>
      </div>

      {resumeError && <p className="error-text" role="alert">{resumeError.message}</p>}
      {progressQuery.isError && <p className="error-text" role="alert">Could not load run progress.</p>}

      {!currentRunId && runsQuery.isSuccess && (
        <p className="scr-empty">No extraction runs yet. <a href="#/argus/new">Start extraction</a></p>
      )}

      {currentRunId && mode === "flow" && (
        <div className="gb-three" data-testid="glasbox-flow">
          <section className="gb-col gb-waiting" aria-label="Waiting companies">
            <header className="gb-col-head">
              <h2>Waiting</h2>
              <span className="mono muted">{buckets.waiting.length}</span>
            </header>
            <div className="gb-stack">
              {buckets.waiting.length === 0 ? <p className="muted gb-empty">No companies waiting.</p> : buckets.waiting.map((c) => renderCard(c))}
            </div>
          </section>

          <section className="gb-flow gb-canvas" aria-label="Extraction flow chart">
            <header className="gb-col-head">
              <h2>Extraction pipeline</h2>
              <div className="gb-legend mono">
                <span className="gb-leg-item"><i className="gb-dot gb-dot-active" />Running</span>
                <span className="gb-leg-item"><i className="gb-dot gb-dot-failed" />Failed</span>
                <span className="gb-leg-item"><i className="gb-dot gb-dot-done" />Done</span>
              </div>
            </header>
            <div className="gb-chain">
              {STAGES.map((stage, idx) => {
                const st = stageNodeState(companies, stage);
                const inStage = buckets.byStage[stage];
                const nextState = idx < STAGES.length - 1 ? stageNodeState(companies, STAGES[idx + 1]) : "idle";
                const edgeActive = idx < STAGES.length - 1 && (st === "active" || nextState === "active");
                const edgeFailed = idx < STAGES.length - 1 && (st === "failed" || nextState === "failed");
                const isSelected = selected?.kind === "stage" && selected.stage === stage;
                return (
                  <div key={stage} className="gb-step-wrap">
                    <div
                      className={`gb-node gb-node-${st}${isSelected ? " gb-node-selected" : ""}`}
                      data-stage={stage}
                      data-state={st}
                    >
                      {idx > 0 && <span className={`gb-handle gb-handle-top gb-handle-${st}`} aria-hidden="true" />}
                      <button type="button" className="gb-node-head" onClick={() => openStage(stage)}>
                        <span className={`gb-beacon gb-beacon-${st}`} aria-hidden="true" />
                        <span className="gb-node-step mono">0{idx + 1}</span>
                        <span className="gb-node-title">{STAGE_LABEL[stage]}</span>
                        <span className="gb-node-count mono">
                          {inStage.length > 0 ? `${inStage.length} ${st === "failed" ? "failed" : "running"}` : st === "done" ? "Done" : "Idle"}
                        </span>
                      </button>
                      {inStage.length > 0 && (
                        <div className="gb-node-cards">
                          {inStage.map((c) => renderCard(c, stage))}
                        </div>
                      )}
                      {idx < STAGES.length - 1 && <span className={`gb-handle gb-handle-bottom gb-handle-${st}`} aria-hidden="true" />}
                    </div>
                    {idx < STAGES.length - 1 && (
                      <div className={`gb-edge${edgeActive ? " gb-edge-running" : ""}${edgeFailed ? " gb-edge-failed" : ""}`} aria-hidden="true">
                        <svg width="40" height="36" viewBox="0 0 40 36" fill="none">
                          <path className="gb-edge-track" d="M20 0 V30" />
                          {edgeActive && <path className="gb-edge-flow" d="M20 0 V30" />}
                          {edgeActive && <circle className="gb-edge-orb" cx="20" cy="4" r="3" />}
                          <path className="gb-edge-arrow" d="M15 26 L20 33 L25 26" />
                        </svg>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          <section className="gb-col gb-done" aria-label="Completed companies">
            <header className="gb-col-head">
              <h2>Done</h2>
              <span className="mono muted">{buckets.done.length}</span>
            </header>
            <div className="gb-stack">
              {buckets.done.length === 0 ? <p className="muted gb-empty">Completed companies appear here.</p> : buckets.done.map((c) => renderCard(c))}
            </div>
          </section>
        </div>
      )}

      {currentRunId && mode === "kanban" && (
        <div className="gb-kanban" data-testid="glasbox-kanban" role="region" aria-label="Extraction Kanban board">
          <div className="gb-kb-col">
            <header className="gb-col-head"><h2>Waiting</h2><span className="mono muted">{buckets.waiting.length}</span></header>
            <div className="gb-stack">{buckets.waiting.map((c) => renderCard(c))}</div>
          </div>
          {STAGES.map((stage) => {
            const st = stageNodeState(companies, stage);
            const inStage = buckets.byStage[stage];
            return (
              <div key={stage} className={`gb-kb-col gb-kb-${st}`}>
                <header className="gb-col-head"><h2>{STAGE_LABEL[stage]}</h2><span className="mono muted">{inStage.length}</span></header>
                <div className="gb-stack">{inStage.map((c) => renderCard(c, stage))}</div>
              </div>
            );
          })}
          <div className="gb-kb-col">
            <header className="gb-col-head"><h2>Done</h2><span className="mono muted">{buckets.done.length}</span></header>
            <div className="gb-stack">{buckets.done.map((c) => renderCard(c))}</div>
          </div>
        </div>
      )}
    </section>
  );
}
