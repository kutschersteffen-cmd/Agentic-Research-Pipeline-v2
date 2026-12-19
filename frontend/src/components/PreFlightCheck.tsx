import { useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { errorDetail } from "../lib/themeLayers";

type PreFlightCompanyInput = {
  company_id: string;
  name?: string;
  region?: string | null;
  sector?: string | null;
  market_cap_usd_m?: number | null;
  has_reusable_extraction?: boolean;
  scope_override?: "in" | "out" | null;
};
type PreFlightSummaryRecord = components["schemas"]["PreFlightSummary"];

interface Props {
  taxonomyId: string;
  activityCount: number;
  companies: PreFlightCompanyInput[];
  onLaunch?: (summary: PreFlightSummaryRecord, batch: boolean) => void;
}

/** Deterministic ($0) Pre-Flight Batch Check panel (AC-4, AC-22): estimates zero-LLM savings,
 * supports 50% batch discount and pilot sample caps, and blocks empty LLM batch launches. */
export function PreFlightCheck({ taxonomyId, activityCount, companies, onLaunch }: Props) {
  const [batch, setBatch] = useState(false);
  const [pilotSize, setPilotSize] = useState<string>("");
  const [summary, setSummary] = useState<PreFlightSummaryRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function evaluate() {
    setBusy(true);
    setError(null);
    const parsedPilot = pilotSize.trim() ? Number(pilotSize) : null;
    try {
      const data = unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/preflight", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: {
            companies: companies.map((c) => ({
              company_id: c.company_id,
              name: c.name ?? "",
              region: c.region ?? null,
              sector: c.sector ?? null,
              market_cap_usd_m: c.market_cap_usd_m ?? null,
              has_reusable_extraction: c.has_reusable_extraction ?? false,
              scope_override: c.scope_override ?? null,
            })),
            activity_count: Math.max(1, activityCount),
            batch,
            pilot_sample_size: parsedPilot && parsedPilot > 0 ? parsedPilot : null,
            cost_per_pair_usd: 0.04,
          },
        }),
      );
      setSummary(data);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Pre-flight batch check">
      <h3>Pre-flight batch check</h3>
      <div className="toolbar">
        <label className="checkbox-label">
          <input type="checkbox" checked={batch} onChange={(e) => setBatch(e.target.checked)} />
          Message Batches API (50% discount)
        </label>
        <label className="field-label">
          Pilot sample cap
          <input
            type="number"
            min={1}
            placeholder="All eligible"
            value={pilotSize}
            onChange={(e) => setPilotSize(e.target.value)}
          />
        </label>
        <button type="button" onClick={() => void evaluate()} disabled={busy}>
          {busy ? "Evaluating…" : "Run pre-flight check"}
        </button>
      </div>
      {error && (
        <p className="error-text" role="alert">
          Pre-flight check failed: {error}
        </p>
      )}
      {summary && (
        <div className="tl-detail">
          <dl className="tl-detail-list">
            <dt>Universe pool</dt>
            <dd className="mono">{summary.total_companies}</dd>
            <dt>Excluded pre-funnel ($0)</dt>
            <dd className="mono">{summary.excluded_pre_funnel}</dd>
            <dt>DB reused ($0)</dt>
            <dd className="mono">{summary.db_reused}</dd>
            <dt>Entering Funnel + LLM</dt>
            <dd className="mono">{summary.entering_funnel}</dd>
            <dt>Estimated cost</dt>
            <dd className="mono">
              ${summary.estimated_cost_usd.toFixed(2)} (saved ${summary.saved_cost_usd.toFixed(2)})
            </dd>
          </dl>
          {!summary.can_launch && (
            <p className="muted" role="status">
              0 to Funnel+LLM — batch launch disabled until at least one eligible issuer enters the funnel.
            </p>
          )}
          <button
            type="button"
            disabled={!summary.can_launch}
            onClick={() => onLaunch?.(summary, batch)}
          >
            Launch Funnel Run
          </button>
        </div>
      )}
    </section>
  );
}
