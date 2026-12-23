import "../styles/themeLab.css";
import { useContext, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { Checks, Debate } from "../components/CompanyDetail";
import { CitationList } from "../components/CitationList";
import { RdLabHead } from "../components/RdLabHead";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { ThemeLayersTable } from "../components/ThemeLayersTable";
import { activatable } from "../lib/activatable";
import { SetupButton } from "../components/workbench/SetupButton";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { FUNNEL_STAGES, funnelCounts, matchKey } from "../lib/matchFunnel";
import {
  activityCoverage,
  DEFAULT_EXPOSURE_BUCKETS,
  GLASBOX_STAGES,
  glasboxStageCounts,
  tierForMatch,
  type ExposureBuckets,
} from "../lib/themeAnalytics";
import { errorDetail, todayUtc } from "../lib/themeLayers";
import { useStableCallback } from "../lib/useStableCallback";
import type { CompanyMatch, RunManifest } from "../types";
import { WorkButton } from "../components/WorkButton";

const EXPOSURE: Record<string, string> = { pure_play: "Pure play", significant: "Significant", minor: "Minor", none: "None" };
const VERDICT: Record<string, string> = { include: "Include", exclude: "Exclude", uncertain: "Uncertain" };
const running = (m: RunManifest | undefined) => m?.status === "pending" || m?.status === "running";

/** What one theme run holds: its manifest (counts refresh while it runs), its results and the layers and review queue of the same run. */
function useMatchRun(runId: string) {
  const manifest = useQuery({ queryKey: ["theme-run", runId], queryFn: () => api.getRun(runId) as Promise<RunManifest>, retry: false, refetchInterval: (q) => (running(q.state.data as RunManifest | undefined) ? 3000 : false) });
  const live = running(manifest.data) ? 3000 : false;
  const results = useQuery({ queryKey: ["theme-run", runId, "results"], queryFn: async () => ((await api.getThemeResults(runId)) as { results: CompanyMatch[] }).results, retry: false, refetchInterval: live });
  const layers = useQuery({ queryKey: ["theme-run", runId, "layers"], queryFn: () => api.getThemeLayers(runId, todayUtc()), retry: false, refetchInterval: live });
  const queue = useQuery({ queryKey: ["theme-run", runId, "review-queue"], queryFn: () => api.getThemeReviewQueue(runId), retry: false, refetchInterval: live });
  return { manifest, results, layers, queue };
}

/** `#/rdLab/match/<run>` (spec research-workbench, slice 6; unified Slice 3): the run on one page, the Funnel from the universe to what waits for a person,
 * plus the 6-stage Glasbox pipeline breakdown and Cancel / Retry controls (AC-5, AC-22). */
export function MatchRun({ runId }: { runId: string }) {
  const { manifest, results, layers, queue } = useMatchRun(runId);
  const [actionError, setActionError] = useState<string | null>(null);
  const counts = funnelCounts({
    manifest: manifest.data ?? null,
    results: results.data ?? null,
    layers: layers.data?.rows.length ?? null,
    pending: queue.data?.pending.length ?? null,
  });
  const glasboxCounts = glasboxStageCounts({
    manifest: manifest.data ?? null,
    results: results.data ?? null,
    pending: queue.data?.pending.length ?? null,
  });
  const panel = useMemo<PanelSelection>(() => ({
    title: "Match companies",
    detail: runId,
    tabs: {},
    panes: [{ id: "setup", label: "Setup", content: <section aria-label="Exposure"><h3>Exposure</h3><ThemeLayersTable runId={runId} results={results.data} /></section> }],
  }), [runId, results.data]);
  useContextSelection(panel);

  async function onCancel() {
    setActionError(null);
    try {
      await api.cancelRun(runId);
      await manifest.refetch();
    } catch (err) {
      setActionError(errorDetail(err));
    }
  }

  async function onRetry() {
    setActionError(null);
    try {
      await api.resumeRun(runId);
      await manifest.refetch();
    } catch (err) {
      setActionError(errorDetail(err));
    }
  }

  return (
    <div className="page scr-page tl-page">
      <RdLabHead title="Match companies" purpose={`Run ${runId}: from the universe to the companies that are kept.`} actions={<SetupButton />} />
      {manifest.data && <p className="muted" role="status">{manifest.data.status}{running(manifest.data) ? `: ${manifest.data.completed_count} of ${manifest.data.company_count} read` : ""}</p>}
      <div className="toolbar">
        {running(manifest.data) && <WorkButton className="danger-outline" onClick={() => onCancel()}>Cancel run</WorkButton>}
        {manifest.data?.status === "failed" && <WorkButton onClick={() => onRetry()}>Resume</WorkButton>}
      </div>
      {actionError && <p className="error-text" role="alert">{actionError}</p>}
      {manifest.isError && <p className="muted">The run itself could not be read; the counts below come from its results.</p>}
      <section aria-labelledby="tl-funnel">
        <h2 id="tl-funnel">Funnel</h2>
        <ol className="tl-funnel">
          {FUNNEL_STAGES.map((stage) => (
            <li key={stage}>
              <span>{stage}</span>
              <span className="mono">{counts[stage] ?? "—"}</span>
            </li>
          ))}
        </ol>
        <p><a href={`#/rdLab/match/${encodeURIComponent(runId)}/review`}>Review the companies</a> · <a href={`#/rdLab/match/${encodeURIComponent(runId)}/results`}>Full results</a></p>
      </section>
      <section aria-labelledby="tl-glasbox">
        <h2 id="tl-glasbox">Glasbox pipeline</h2>
        <ol className="tl-funnel" aria-label="Glasbox stages">
          {GLASBOX_STAGES.map((stage) => (
            <li key={stage.id}>
              <span>{stage.label}</span>
              <span className="mono">{glasboxCounts[stage.id] ?? "—"}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

/** `#/rdLab/match/<run>/review`: every assessed company of the run in one table or post-run Value-Chain Graph view,
 * with live deterministic Exposure Buckets (AC-17, AC-26) and Keep / Drop review decisions. */
export function MatchReview({ runId }: { runId: string }) {
  const client = useQueryClient();
  const results = useQuery({ queryKey: ["theme-run", runId, "results"], queryFn: async () => ((await api.getThemeResults(runId)) as { results: CompanyMatch[] }).results, retry: false });
  const rows = useMemo(() => results.data ?? [], [results.data]);
  const showPanel = useContext(PanelShowContext);
  const [view, setView] = useState<"table" | "graph">("table");
  const [buckets, setBuckets] = useState<ExposureBuckets>(DEFAULT_EXPOSURE_BUCKETS);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [source, setSource] = useState<ActiveSource | null>(null);
  const [decided, setDecided] = useState<Record<string, "approve" | "reject">>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const selected = rows.find((m) => matchKey(m) === selectedKey);
  const coverage = useMemo(() => activityCoverage(rows, buckets), [rows, buckets]);

  const decide = useStableCallback(async (m: CompanyMatch, decision: "approve" | "reject") => {
    setError(null);
    setBusy(true);
    try {
      await api.submitThemeReview(runId, { item_key: matchKey(m), decision });
      setDecided((d) => ({ ...d, [matchKey(m)]: decision }));
      void client.invalidateQueries({ queryKey: ["theme-run", runId] });
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  });

  const panel = useMemo<PanelSelection | null>(() => selected ? {
    title: `${selected.name}${selected.ticker ? ` (${selected.ticker})` : ""}`,
    detail: selected.activity_name,
    clearOnEscape: () => setSelectedKey(null),
    actions: (
      <div data-box="decision" className="toolbar decision-bar">
        <button type="button" disabled={busy} aria-busy={busy} onClick={() => void decide(selected, "approve")}>Keep</button>
        <button type="button" className="danger-outline" disabled={busy} aria-busy={busy} onClick={() => void decide(selected, "reject")}>Drop</button>
        {decided[matchKey(selected)] && <span className="muted" role="status">{decided[matchKey(selected)] === "approve" ? "Kept" : "Dropped"}</span>}
        {error && <span className="error-text" role="alert">{error}</span>}
      </div>
    ),
    tabs: {
      source: source ? <SourcePanel inPanel source={source} onClose={() => setSource(null)} /> : (selected.citations ?? []).length > 0 ? <CitationList citations={selected.citations} onOpenSource={setSource} /> : <p className="muted">Nothing recorded for this company.</p>,
      checks: <Checks m={selected} />,
    },
    panes: [{ id: "result", label: "Result", content: <StageResult m={selected} /> }],
  } : null, [selected, source, decided, error, busy, decide]);
  useContextSelection(panel);

  return (
    <div className="page scr-page tl-page">
      <RdLabHead title="Match review" purpose={`Run ${runId}: every assessed company. Keep or drop each one.`} />
      {results.isError && <p className="error-text" role="alert">The results could not be loaded: {errorDetail(results.error)}</p>}
      <div className="toolbar">
        <div role="tablist" aria-label="Step 4 view" className="tg-seg">
          <button type="button" role="tab" aria-selected={view === "table"} onClick={() => setView("table")}>Table</button>
          <button type="button" role="tab" aria-selected={view === "graph"} onClick={() => setView("graph")}>Value-Chain Graph</button>
        </div>
        <label className="field-label">
          High ≥ %
          <input type="number" min={0} max={100} value={buckets.high} onChange={(e) => setBuckets((b) => ({ ...b, high: Number(e.target.value) }))} />
        </label>
        <label className="field-label">
          Medium ≥ %
          <input type="number" min={0} max={100} value={buckets.medium} onChange={(e) => setBuckets((b) => ({ ...b, medium: Number(e.target.value) }))} />
        </label>
        <label className="field-label">
          Low ≥ %
          <input type="number" min={0} max={100} value={buckets.low} onChange={(e) => setBuckets((b) => ({ ...b, low: Number(e.target.value) }))} />
        </label>
      </div>
      {view === "table" ? (
        <div className="scroll-box scroll-page">
          <table className="tl-table" aria-label="Assessed companies">
            <thead><tr><th>Company</th><th>Activity</th><th>Verdict</th><th>Exposure</th><th>Tier</th><th>Confidence</th><th>Review</th></tr></thead>
            <tbody>
              {rows.map((m) => {
                const k = matchKey(m);
                return (
                  <tr key={k} data-selected={k === selectedKey || undefined} aria-selected={k === selectedKey} className="clickable-row" {...activatable(() => { setSelectedKey(k); setSource(null); showPanel(); })}>
                    <td>{m.name}{m.ticker && <span className="muted"> ({m.ticker})</span>}</td>
                    <td>{m.activity_name}</td>
                    <td>{VERDICT[m.verdict] ?? m.verdict}</td>
                    <td>{EXPOSURE[m.exposure_estimate] ?? m.exposure_estimate}</td>
                    <td>{tierForMatch(m, buckets)}</td>
                    <td className="mono">{Math.round((m.calibrated_confidence ?? m.confidence) * 100)}%</td>
                    <td>{decided[k] ? (decided[k] === "approve" ? "Kept" : "Dropped") : m.flagged_for_review ? "Waits" : "Auto-accepted"}</td>
                  </tr>
                );
              })}
              {rows.length === 0 && <tr><td colSpan={7} className={results.isPending ? "muted loading" : "muted"}>{results.isPending ? "Loading the results…" : "No results yet."}</td></tr>}
            </tbody>
          </table>
        </div>
      ) : (
        <section aria-label="Value-chain coverage">
          {coverage.length === 0 ? (
            <p className="muted">No completed batch results yet. Launch a Funnel run to populate post-run value-chain coverage.</p>
          ) : (
            <ul className="tg-links" aria-label="Activity coverage">
              {coverage.map((node) => (
                <li key={node.activityId}>
                  <div>
                    <strong>{node.activityName}</strong> ·{" "}
                    <span className="mono">{node.included}/{node.total} matched · avg {node.avgConfidencePct}%</span>
                  </div>
                  {node.issuers.length > 0 && (
                    <p className="muted">
                      {node.issuers.map((i) => `${i.name} (${i.tier}, ${i.confidencePct}%)`).join(" · ")}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      <p><a href={`#/rdLab/match/${encodeURIComponent(runId)}`}>Back to the funnel</a></p>
    </div>
  );
}

/** The panel's Result tab: the company's result at each stage of the funnel. */
function StageResult({ m }: { m: CompanyMatch }) {
  return (
    <div className="tl-detail">
      <ol className="tl-funnel">
        <li><span>Read</span><span>{m.evidence_status ? m.evidence_status.replace(/_/g, " ") : "—"}</span></li>
        <li><span>Exposure</span><span>{EXPOSURE[m.exposure_estimate] ?? m.exposure_estimate}</span></li>
        <li><span>Verdict</span><span>{VERDICT[m.verdict] ?? m.verdict} · {Math.round((m.calibrated_confidence ?? m.confidence) * 100)}%</span></li>
        <li><span>Review</span><span>{m.flagged_for_review ? "Waits for a person" : "Auto-accepted"}</span></li>
      </ol>
      <Debate m={m} />
    </div>
  );
}
