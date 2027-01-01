import { useContext, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { reviewHref } from "../lib/argusFlow";
import { ARGUS_RUN_TYPES, label } from "../lib/argusStart";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { queryKeys } from "../lib/queryClient";
import { GLYPH, STAGE_LABEL, STAGES, isActive, pickRun, type CompanyProgress, type RunProgress, type Stage, type StageStatus } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { POLL_MS } from "../lib/useArgusRun";
import { useResume } from "../lib/useResume";
import { useStopRun } from "../lib/useStopRun";
import { useStableCallback } from "../lib/useStableCallback";
import "../styles/argusGlasbox.css";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { Fold } from "../components/workbench/Fold";
import { useListSearch } from "../lib/useListSearch";
import { GAP } from "../lib/gap";

export type GlasboxMode = "overview" | "flow" | "matrix";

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
  if (sp.total_fields != null && sp.total_fields > 0) return `${sp.done_fields}/${sp.total_fields}`;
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

function durationSec(started: string | null | undefined, ended: string | null | undefined): number | null {
  if (!started) return null;
  const s = new Date(started).getTime();
  const e = ended ? new Date(ended).getTime() : Date.now();
  if (Number.isNaN(s) || Number.isNaN(e) || e < s) return null;
  return (e - s) / 1000;
}

const STAGE_TECH: Record<Stage, string> = {
  read: `Docling${GAP}Hybrid OCR`,
  find: "Vector + BM25 → Rerank",
  extract: `Gemini${GAP}Claude`,
  check: "Cross-Model Verify",
  combine: "Adjudicate & Commit",
};

/** Per-stage run totals: done/failed/active counts and the average duration over the companies that started it. */
function stageTotals(companies: CompanyProgress[]) {
  const rows = STAGES.map((stage) => {
    const statuses = companies.map((c) => c.stages[stage]?.status ?? "not_reached");
    const durations = companies
      .map((c) => durationSec(c.stages[stage]?.started_at, c.stages[stage]?.ended_at))
      .filter((d): d is number => d != null);
    return {
      stage,
      total: companies.length,
      done: statuses.filter((s) => s === "done" || s === "skipped").length,
      failed: statuses.filter((s) => s === "failed").length,
      running: statuses.filter((s) => s === "running").length,
      sec: durations.length > 0 ? durations.reduce((a, b) => a + b, 0) / durations.length : null,
    };
  });
  const maxSec = Math.max(1, ...rows.map((r) => r.sec ?? 0));
  return rows.map((r) => ({
    ...r,
    pct: r.sec != null ? Math.max(8, Math.round((r.sec / maxSec) * 100)) : r.total > 0 ? Math.round((r.done / r.total) * 100) : 0,
    tone: r.failed > 0 ? "failed" : r.running > 0 ? "running" : r.total > 0 && r.done === r.total ? "done" : "not_reached",
  }));
}

/** A run as the picker says it, in words. */
const RUN_WORD: Record<string, string> = { completed: "done", partially_completed: "partly done", running: "running", pending: "waiting", failed: "failed", cancelled: "stopped" };

const STATE_WORD: Record<StageStatus, string> = { done: "Done", running: "Running", failed: "Failed", skipped: "Skipped", not_reached: "Waiting" };

/** The first view of Progress (spec new-screens, slice 2): five steps with how many companies are through each, then one row per company. */
function GlasboxOverview({ companies, streamList, onOpen, selectedId }: { companies: CompanyProgress[]; streamList: React.ReactNode; onOpen: (c: CompanyProgress) => void; selectedId: string | null }) {
  const totals = stageTotals(companies);
  const { shown, search } = useListSearch(companies, (c) => c.name, "Search company");
  return (
    <div className="gb-overview" data-testid="glasbox-overview">
      <ol className="gb-steps" aria-label="Steps">
        {totals.map((t) => (
          <li key={t.stage}>
            <strong>{STAGE_LABEL[t.stage]}</strong>
            <div className="gb-wf-track"><div className={`gb-wf-bar gb-wf-${t.tone}`} style={{ width: `${t.total > 0 ? Math.round((t.done / t.total) * 100) : 0}%` }} /></div>
            <span className="muted">{t.done} of {t.total} {t.total === 1 ? "company" : "companies"}</span>
            {t.failed > 0 && <span className="gb-st-failed">{t.failed} failed</span>}
          </li>
        ))}
      </ol>
      {search}
      <div className="scroll-box gb-overview-table" role="region" aria-label="Companies" tabIndex={0}>
        <table className="plain-table phone-rows">
          <thead>
            <tr>
              <th scope="col">Company</th>
              {STAGES.map((s) => <th key={s} scope="col">{STAGE_LABEL[s]}</th>)}
              <th scope="col">Fields</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((c) => {
              const fields = STAGES.map((s) => c.stages[s]).find((sp) => sp?.total_fields);
              return (
                <tr key={c.company_id} aria-selected={selectedId === c.company_id} tabIndex={0} onClick={() => onOpen(c)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen(c))}>
                  <td data-name>{c.name}</td>
                  {STAGES.map((s) => {
                    const st = c.stages[s]?.status ?? "not_reached";
                    return <td key={s} data-label={STAGE_LABEL[s]} className={`gb-st gb-st-${st}`}><span aria-hidden="true">{GLYPH[st]}</span> {STATE_WORD[st]}</td>;
                  })}
                  <td data-label="Fields" className="mono">{fields ? `${fields.done_fields} of ${fields.total_fields}` : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Fold title="Log" summary="What the steps did, newest first">{streamList}</Fold>
    </div>
  );
}

/** `#/argus/glasbox[/<runId>]`: Glasbox v2 live extraction engine room.
 * Switches between LangGraph-style top-down Flow DAG (with live telemetry & pulsing active node/edge)
 * and a scalable GitHub Actions-style Matrix table (Company × 5 stages) with collapsible Engine Stream
 * and Right Panel Waterfall + Done list. */
export function ArgusGlasbox({ runId }: { runId: string | null }) {
  const [mode, setMode] = useState<GlasboxMode>("overview");
  const [pickedRunId, setPickedRunId] = useState<string | null>(runId);
  const [statusFilter, setStatusFilter] = useState<"all" | "running" | "failed" | "done">("all");
  const [streamOpen, setStreamOpen] = useState(true);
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
  const { stopping, error: stopError, stop } = useStopRun(activeRun);

  const progressQuery = useQuery({
    queryKey: currentRunId ? queryKeys.runProgress(currentRunId) : ["runProgress", "none"],
    queryFn: () => api.getRunProgress(currentRunId!) as Promise<RunProgress>,
    enabled: Boolean(currentRunId),
    refetchInterval: (q) => (running && (q.state.data || q.state.status !== "error") ? POLL_MS : false), // a first read that failed waits for Try again
  });

  const companies = useMemo(() => progressQuery.data?.companies ?? [], [progressQuery.data]);
  const read = currentRunId ? Boolean(progressQuery.data) : Boolean(runsQuery.data); // steps and log come together once they are known, so nothing below them jumps
  const buckets = useMemo(() => classifyCompanies(companies), [companies]);
  const failedCompanies = useMemo(
    () => companies.filter((c) => STAGES.some((s) => c.stages[s]?.status === "failed")),
    [companies],
  );
  const activeCompanies = useMemo(
    () => companies.filter((c) => STAGES.some((s) => c.stages[s]?.status === "running")),
    [companies],
  );
  const filteredCompanies = useMemo(() => {
    if (statusFilter === "running") return activeCompanies;
    if (statusFilter === "failed") return failedCompanies;
    if (statusFilter === "done") return buckets.done;
    return companies;
  }, [companies, activeCompanies, failedCompanies, buckets.done, statusFilter]);

  const hasFailure = activeRun?.status === "failed" || failedCompanies.length > 0;

  const streamEntries = useMemo(() => {
    const entries: { key: string; at: string; company: string; stage: Stage; status: StageStatus; detail: string }[] = [];
    for (const c of companies) {
      for (const s of STAGES) {
        const sp = c.stages[s];
        if (!sp || sp.status === "not_reached") continue;
        const at = sp.ended_at ?? sp.started_at ?? "";
        const detail = sp.error
          ? sp.error
          : sp.total_fields != null && sp.total_fields > 0
            ? `${sp.done_fields}/${sp.total_fields} fields`
            : stageBadge(sp.status);
        entries.push({ key: `${c.company_id}/${s}`, at, company: c.name, stage: s, status: sp.status, detail });
      }
    }
    return entries.sort((a, b) => b.at.localeCompare(a.at)).slice(0, 40);
  }, [companies]);

  const onRestart = useStableCallback(() => {
    if (!currentRunId) return;
    void resume(currentRunId, async () => {
      // The run keeps its old state until the worker takes it, so the button says "Restarting…" until then (20 s at most).
      for (let i = 0; i < 20; i++) {
        const run = (await runsQuery.refetch()).data?.find((r) => r.run_id === currentRunId);
        if (!run || isActive(run) || run.updated_at !== activeRun?.updated_at) break;
        await new Promise((done) => setTimeout(done, 1000));
      }
      await progressQuery.refetch();
    });
  });

  const openCompany = (c: CompanyProgress) => {
    setSelected({ kind: "company", id: c.company_id });
    showPanel();
  };
  const openStage = (stage: Stage) => {
    setSelected({ kind: "stage", stage });
    showPanel();
  };

  const donePaneContent = useMemo(() => buckets.done.length === 0 ? (
    <p className="muted">Completed companies appear here.</p>
  ) : (
    <>
      <ul className="wb-lines">
        {buckets.done.slice(0, 8).map((c) => (
          <li key={c.company_id}>
            <button type="button" className="link-button" onClick={() => setSelected({ kind: "company", id: c.company_id })}>{c.name}</button>
            <span className="mono muted">{c.percent != null ? `${Math.round(c.percent)}%` : "100%"}</span>
          </li>
        ))}
      </ul>
      {currentRunId && <p><a href={`#/argus/review/${encodeURIComponent(currentRunId)}`}>Open completed in Review</a></p>}
    </>
  ), [buckets.done, currentRunId]);

  const runWaterfall = useMemo(() => (
    <ul className="gb-waterfall" data-testid="glasbox-waterfall">
      {stageTotals(companies).map((r) => (
        <li key={r.stage} className="gb-wf-row">
          <div className="gb-wf-head">
            <strong>{STAGE_LABEL[r.stage]}</strong>
            <span className="mono muted">{r.sec != null ? `${r.sec.toFixed(1)}s` : `${r.done}/${r.total}`}</span>
          </div>
          <div className="gb-wf-track"><div className={`gb-wf-bar gb-wf-${r.tone}`} style={{ width: `${r.pct}%` }} /></div>
          <span className="muted">
            {STAGE_TECH[r.stage]}{GAP}{r.failed > 0 ? `${r.failed} failed` : r.running > 0 ? `${r.running} active` : `${r.done}/${r.total} done`}
          </span>
        </li>
      ))}
    </ul>
  ), [companies]);

  const panelSelection = useMemo<PanelSelection | null>(() => {
    if (!currentRunId) return null;
    if (selected?.kind === "company") {
      const c = companies.find((x) => x.company_id === selected.id);
      if (!c) return null;
      const failedStage = STAGES.find((s) => c.stages[s]?.status === "failed");
      const maxDur = Math.max(1, ...STAGES.map((s) => durationSec(c.stages[s]?.started_at, c.stages[s]?.ended_at) ?? 0));
      return {
        title: c.name,
        detail: `${c.company_id}${c.percent != null ? `, ${Math.round(c.percent)}%` : ""}`,
        clearOnEscape: () => setSelected(null),
        actions: (
          <div className="gb-panel-actions">
            {failedStage && (
              <button type="button" className="btn-primary" disabled={busyId === currentRunId} aria-busy={busyId === currentRunId} onClick={onRestart}><Icon name="Refresh" />
                Restart run
              </button>
            )}
            <a className="btn-ghost" href={`#/argus/inspector/${encodeURIComponent(currentRunId)}/${encodeURIComponent(c.company_id)}`}>Open in Inspector</a>
          </div>
        ),
        tabs: {},
        panes: [
          {
            id: "waterfall",
            label: "Waterfall",
            content: (
              <div className="gb-waterfall">
                {STAGES.map((s) => {
                  const sp = c.stages[s];
                  const st = sp?.status ?? "not_reached";
                  const dur = durationSec(sp?.started_at, sp?.ended_at);
                  const pct = dur != null ? Math.min(100, Math.max(6, (dur / maxDur) * 100)) : st === "done" ? 100 : 0;
                  return (
                    <div key={s} className="gb-wf-row">
                      <div className="gb-wf-head">
                        <strong>{STAGE_LABEL[s]}</strong>
                        <span className={`gb-st gb-st-${st}`}>{stageBadge(st)}</span>
                        <span className="mono muted">
                          {dur != null ? `${dur.toFixed(1)}s` : sp?.total_fields ? `${sp.done_fields}/${sp.total_fields}` : "—"}
                        </span>
                      </div>
                      <div className="gb-wf-track">
                        <div className={`gb-wf-bar gb-wf-${st}`} style={{ width: `${pct}%` }} />
                      </div>
                      {sp?.error && <p className="error-text gb-wf-err">{sp.error}</p>}
                    </div>
                  );
                })}
              </div>
            ),
          },
          { id: "done", label: `Done (${buckets.done.length})`, content: donePaneContent },
        ],
      };
    }
    if (selected?.kind === "stage") {
      const stage = selected.stage;
      const here = buckets.byStage[stage];
      const st = stageNodeState(companies, stage);
      return {
        title: `Stage, ${STAGE_LABEL[stage]}`,
        detail: `${here.length} active, ${companies.filter((c) => c.stages[stage]?.status === "done").length} done of ${companies.length}`,
        clearOnEscape: () => setSelected(null),
        actions: st === "failed" ? (
          <button type="button" className="btn-primary" disabled={busyId === currentRunId} aria-busy={busyId === currentRunId} onClick={onRestart}><Icon name="Refresh" />
            Restart run
          </button>
        ) : undefined,
        tabs: {},
        panes: [
          {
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
          },
          { id: "waterfall", label: "Waterfall", content: runWaterfall },
          { id: "done", label: `Done (${buckets.done.length})`, content: donePaneContent },
        ],
      };
    }
    return {
      title: "Progress",
      detail: `${buckets.done.length} done, ${activeCompanies.length} running, ${failedCompanies.length} failed`,
      tabs: {},
      panes: [
        { id: "waterfall", label: "Waterfall", content: runWaterfall },
        { id: "done", label: `Done (${buckets.done.length})`, content: donePaneContent },
      ],
    };
  }, [selected, currentRunId, companies, buckets, activeCompanies.length, failedCompanies.length, busyId, donePaneContent, runWaterfall, onRestart]);

  const streamList = (
    <ul className="gb-stream-list">
      {streamEntries.length === 0 ? (
        <li className="muted">
          {currentRunId
            ? activeRun?.status === "cancelled" ? "The run was stopped before a company was finished." : "Waiting for pipeline events…"
            : "Ready — launch an extraction to stream parser, retrieval, model, and verifier events."}
        </li>
      ) : (
        streamEntries.map((ev) => (
          <li key={ev.key} className={`gb-st-${ev.status}`}>
            <span className="gb-stream-stage">{STAGE_LABEL[ev.stage]}</span>
            <span className="gb-stream-co">{ev.company}</span>
            <span className="gb-stream-detail">{ev.detail}</span>
          </li>
        ))
      )}
    </ul>
  );

  useContextSelection(panelSelection);

  return (
    <section className="scr gb-page" data-testid="argus-glasbox">
      <ScreenHead title="Progress" />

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
            {argusRuns.length === 0 && <option value="">{runsQuery.data ? "No extraction runs" : runsQuery.isError ? "Runs not loaded" : "Loading runs…"}</option>}
            {argusRuns.map((r) => (
              <option key={r.run_id} value={r.run_id}>{label(r)}, {RUN_WORD[r.status] ?? r.status}</option>
            ))}
          </select>
        </div>

        <div className="seg" role="group" aria-label="Glasbox view mode">
          <button type="button" aria-pressed={mode === "overview"} onClick={() => setMode("overview")}>Overview</button>
          <button type="button" aria-pressed={mode === "flow"} onClick={() => setMode("flow")}>Flow</button>
          <button type="button" aria-pressed={mode === "matrix"} onClick={() => setMode("matrix")}>Matrix</button>
        </div>

        {currentRunId && read && <div className="gb-summary mono muted">
          <span>{companies.length} {companies.length === 1 ? "company" : "companies"}</span>
          <span>{GAP}{buckets.done.length} done</span>
          {activeCompanies.length > 0 && <span className="gb-st-running">{GAP}{activeCompanies.length} running</span>}
          {failedCompanies.length > 0 && <span className="gb-st-failed">{GAP}{failedCompanies.length} failed</span>}
          {activeRun?.status === "cancelled" && buckets.waiting.length > 0 && <span>{GAP}{buckets.waiting.length} not read</span>}
        </div>}

        <div className="gb-actions">
          {running && <button type="button" className="secondary" disabled={stopping} aria-busy={stopping} onClick={() => void stop()}><Icon name="Stop" />Stop run</button>}
          {currentRunId && (hasFailure || activeRun?.status === "cancelled") && (
            <button type="button" className="btn-primary" disabled={busyId === currentRunId} aria-busy={busyId === currentRunId} onClick={onRestart}><Icon name="Refresh" />
              Restart run
            </button>
          )}
          {currentRunId && !running && <a className="button-link" href={reviewHref(currentRunId)}>Continue to review</a>}
        </div>
      </div>

      {stopError && <p className="error-text" role="alert">The run could not be stopped: {stopError}.</p>}
      {resumeError && <p className="error-text" role="alert">{resumeError.message}</p>}
      {runsQuery.isError && <LoadError what="Runs" error={runsQuery.error} />}
      {progressQuery.isError && <LoadError what="Run progress" error={progressQuery.error} />}

      {!read && !runsQuery.isError && !progressQuery.isError && <p className="muted loading" role="status">{currentRunId ? "Loading the progress…" : "Loading the runs…"}</p>}
      {!currentRunId && runsQuery.data && (
        <p className="scr-empty">No extraction runs yet. <a href="#/argus/new">Start extraction</a> to watch live companies flow through the 5 stages below.</p>
      )}

      {mode === "overview" && read && <GlasboxOverview companies={companies} streamList={streamList} onOpen={openCompany} selectedId={selected?.kind === "company" ? selected.id : null} />}

      {mode === "flow" && read && (
        <div className="gb-flow-wrap" data-testid="glasbox-flow">
          <div className="gb-chain" data-finished={!running && companies.length > 0 && buckets.done.length === companies.length ? "" : undefined}>
            {STAGES.map((stage, idx) => {
              const st = stageNodeState(companies, stage);
              const inStage = buckets.byStage[stage];
              const doneHere = companies.filter((c) => c.stages[stage]?.status === "done").length;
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
                    data-box="node"
                  >
                    {idx > 0 && <span className={`gb-handle gb-handle-top gb-handle-${st}`} aria-hidden="true" />}
                    <button type="button" className="gb-node-head" onClick={() => openStage(stage)}>
                      <span className={`gb-beacon gb-beacon-${st}`} aria-hidden="true" />
                      <span className="gb-node-step mono">0{idx + 1}</span>
                      <span className="gb-node-title">{STAGE_LABEL[stage]}</span>
                      <span className="gb-node-count mono">
                        {doneHere}/{companies.length} done{inStage.length > 0 ? `${GAP}${inStage.length} ${st === "failed" ? "failed" : "active"}` : ""}
                      </span>
                    </button>
                    {inStage.length > 0 && (
                      <ul className="gb-node-rows">
                        {inStage.map((c) => {
                          const cFailed = c.stages[stage]?.status === "failed";
                          const active = selected?.kind === "company" && selected.id === c.company_id;
                          return (
                            <li key={c.company_id}>
                              <button
                                type="button"
                                className={`gb-node-row${cFailed ? " gb-row-failed" : ""}${active ? " gb-row-selected" : ""}`}
                                aria-pressed={active}
                                onClick={() => openCompany(c)}
                              >
                                <span className="gb-row-name">{c.name}</span>
                                <span className="gb-row-meta mono">{fieldMeta(c, stage)}</span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                    {idx < STAGES.length - 1 && <span className={`gb-handle gb-handle-bottom gb-handle-${st}`} aria-hidden="true" />}
                  </div>
                  {idx < STAGES.length - 1 && (
                    <div className={`gb-edge${edgeActive ? " gb-edge-running" : ""}${edgeFailed ? " gb-edge-failed" : ""}`} aria-hidden="true">
                      <svg width="40" height="32" viewBox="0 0 40 32" fill="none">
                        <path className="gb-edge-track" d="M20 0 V26" />
                        {edgeActive && <path className="gb-edge-flow" d="M20 0 V26" />}
                        <path className="gb-edge-arrow" d="M15 22 L20 29 L25 22" />
                      </svg>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {mode === "matrix" && read && (
        <div className="gb-matrix-wrap" data-testid="glasbox-matrix" role="region" aria-label="Extraction matrix">
          <div className="chips" role="group" aria-label="Filter companies">
            {([
              ["all", `All (${companies.length})`],
              ["running", `Running (${activeCompanies.length})`],
              ["failed", `Failed (${failedCompanies.length})`],
              ["done", `Done (${buckets.done.length})`],
            ] as const).map(([id, text]) => (
              <button key={id} type="button" aria-pressed={statusFilter === id} onClick={() => setStatusFilter(id)}>{text}</button>
            ))}
          </div>
          <div className="wb-scroll wb-fixed" role="region" aria-label="Companies" tabIndex={0}>
            <table className="plain-table gb-matrix-table">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  {STAGES.map((s) => <th key={s} scope="col">{STAGE_LABEL[s]}</th>)}
                  <th scope="col">Progress</th>
                  <th scope="col"><span className="visually-hidden">Action</span></th>
                </tr>
              </thead>
              <tbody>
                {filteredCompanies.map((c) => {
                  const cFailed = STAGES.some((s) => c.stages[s]?.status === "failed");
                  const isSel = selected?.kind === "company" && selected.id === c.company_id;
                  return (
                    <tr key={c.company_id} aria-selected={isSel} tabIndex={0} onClick={() => openCompany(c)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), openCompany(c))}>
                      <td><strong>{c.name}</strong></td>
                      {STAGES.map((s) => {
                        const sp = c.stages[s];
                        const st = sp?.status ?? "not_reached";
                        return (
                          <td key={s} className={`mono gb-st gb-st-${st}`}>
                            <span aria-label={`${STAGE_LABEL[s]}: ${stageBadge(st)}`}>{GLYPH[st]}</span>
                            {sp?.total_fields ? ` ${sp.done_fields}/${sp.total_fields}` : ""}
                          </td>
                        );
                      })}
                      <td className="mono">{c.percent != null ? `${Math.round(c.percent)}%` : "—"}</td>
                      <td>
                        {cFailed && (
                          <button type="button" className="link-button" disabled={busyId === currentRunId} aria-busy={busyId === currentRunId} onClick={(e) => { e.stopPropagation(); onRestart(); }}>
                            Retry
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {read && mode !== "overview" && <section className="gb-stream" aria-label="Engine stream" data-testid="glasbox-engine-drawer">
        <button type="button" className="gb-stream-toggle" aria-label="Engine stream" aria-expanded={streamOpen} onClick={() => setStreamOpen((v) => !v)}>
          <span>Log</span>
          <span>{streamEntries.length} events{GAP}{streamOpen ? "Hide" : "Show"}<Icon name="Deeper" /></span>
        </button>
        {streamOpen && streamList}
      </section>}
    </section>
  );
}
