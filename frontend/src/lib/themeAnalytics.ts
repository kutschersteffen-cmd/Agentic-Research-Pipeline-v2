import type { CompanyMatch, RunManifest } from "../types";

export const GLASBOX_STAGES = [
  { id: "rules", label: "01 · Rules & Cheap Filters ($0)" },
  { id: "read", label: "02 · Read & Parse" },
  { id: "funnel", label: "03 · Funnel (Embed → Rerank → Role-NLI)" },
  { id: "extract", label: "04 · Extract" },
  { id: "verify", label: "05 · Cross-Model Verify" },
  { id: "commit", label: "06 · Tiering & Audit Commit" },
] as const;

export type GlasboxStageId = (typeof GLASBOX_STAGES)[number]["id"];

export interface ExposureBuckets {
  high: number;
  medium: number;
  low: number;
}

export const DEFAULT_EXPOSURE_BUCKETS: ExposureBuckets = {
  high: 50,
  medium: 20,
  low: 5,
};

export type MatchTier =
  | "High"
  | "Medium"
  | "Low"
  | "Innovator"
  | "Below threshold"
  | "Not Disclosed"
  | "Not Yet Run"
  | "Failed";

/** Live deterministic counts across the 6 transparent Glasbox pipeline stages (AC-5). */
export function glasboxStageCounts(input: {
  manifest: Pick<RunManifest, "company_count" | "completed_count"> | null;
  results: CompanyMatch[] | null;
  pending: number | null;
}): Record<GlasboxStageId, number | null> {
  const results = input.results;
  const included = results ? results.filter((r) => r.verdict === "include") : null;
  const withRevenue = results
    ? results.filter(
        (r) => r.revenue_exposure?.revenue?.value_pct != null || r.revenue_exposure?.capex?.value_pct != null,
      )
    : null;
  const verified = included ? included.filter((r) => !r.flagged_for_review) : null;
  return {
    rules: input.manifest?.company_count ?? null,
    read: input.manifest?.completed_count ?? null,
    funnel: included?.length ?? null,
    extract: withRevenue?.length ?? null,
    verify: verified?.length ?? null,
    commit: results && input.pending != null ? Math.max(0, (included?.length ?? 0) - input.pending) : verified?.length ?? null,
  };
}

/** Deterministic client-side re-tiering against Exposure Buckets with strict 3-state empty values and Method C Innovator role (AC-17). */
export function tierForMatch(m: CompanyMatch, buckets: ExposureBuckets = DEFAULT_EXPOSURE_BUCKETS): MatchTier {
  if (m.evidence_status === "not_assessed") return "Not Yet Run";
  if (m.evidence_status === "no_documents") return "Failed";
  const revPct = m.revenue_exposure?.revenue?.value_pct ?? null;
  const capexPct = m.revenue_exposure?.capex?.value_pct ?? null;

  if (revPct !== null) {
    if (revPct >= buckets.high) return "High";
    if (revPct >= buckets.medium) return "Medium";
    if (revPct >= buckets.low) return "Low";
    if (capexPct !== null && capexPct >= buckets.medium) return "Innovator";
    return "Below threshold";
  }

  if (capexPct !== null && capexPct >= buckets.medium) return "Innovator";
  if (m.verdict === "include") {
    if (m.exposure_estimate === "pure_play") return "High";
    if (m.exposure_estimate === "significant") return "Medium";
    if (m.exposure_estimate === "minor") return "Low";
  }
  return "Not Disclosed";
}

export interface ActivityCoverageNode {
  activityId: string;
  activityName: string;
  total: number;
  included: number;
  avgConfidencePct: number;
  issuers: Array<{ companyId: string; name: string; tier: MatchTier; confidencePct: number }>;
}

/** Post-run Funnel coverage grouped by activity for Step 4's Value-Chain Graph view (AC-26). */
export function activityCoverage(
  results: CompanyMatch[],
  buckets: ExposureBuckets = DEFAULT_EXPOSURE_BUCKETS,
): ActivityCoverageNode[] {
  const byActivity = new Map<string, { name: string; rows: CompanyMatch[] }>();
  for (const row of results) {
    const existing = byActivity.get(row.activity_id);
    if (existing) {
      existing.rows.push(row);
    } else {
      byActivity.set(row.activity_id, { name: row.activity_name, rows: [row] });
    }
  }
  return [...byActivity.entries()].map(([activityId, { name, rows }]) => {
    const includedRows = rows.filter((r) => r.verdict === "include");
    const avgConf =
      includedRows.length > 0
        ? Math.round(
            (includedRows.reduce((acc, r) => acc + (r.calibrated_confidence ?? r.confidence), 0) / includedRows.length) *
              100,
          )
        : 0;
    return {
      activityId,
      activityName: name,
      total: rows.length,
      included: includedRows.length,
      avgConfidencePct: avgConf,
      issuers: includedRows.map((r) => ({
        companyId: r.company_id,
        name: r.name,
        tier: tierForMatch(r, buckets),
        confidencePct: Math.round((r.calibrated_confidence ?? r.confidence) * 100),
      })),
    };
  });
}
