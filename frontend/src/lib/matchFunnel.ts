import type { CompanyMatch, RunManifest } from "../types.ts";

// The Funnel of Match companies (spec research-workbench, slice 6): seven stages and the count each endpoint gives, else none.

export const FUNNEL_STAGES = ["Universe", "Pre-screen", "Read", "Exposure", "Kept", "Auto-accepted", "Review"] as const;
export type FunnelStage = (typeof FUNNEL_STAGES)[number];

export type FunnelInput = {
  manifest: Pick<RunManifest, "company_count" | "completed_count"> | null;
  /** `GET /api/themes/runs/<run>/results`: null while it has not answered. */
  results: CompanyMatch[] | null;
  /** The rows of `GET /api/themes/runs/<run>/layers`. */
  layers: number | null;
  /** The pending items of `GET /api/themes/runs/<run>/review-queue`. */
  pending: number | null;
};

/** The count of each stage, `null` ("—") where no endpoint gives one. Kept counts strictly `verdict === "include"` results (AC-9); Auto-accepted those included results that need no review. */
export function funnelCounts({ manifest, results, layers, pending }: FunnelInput): Record<FunnelStage, number | null> {
  const included = results ? results.filter((r) => r.verdict === "include") : null;
  return {
    Universe: manifest?.company_count ?? null,
    "Pre-screen": null,
    Read: manifest?.completed_count ?? null,
    Exposure: layers,
    Kept: included?.length ?? null,
    "Auto-accepted": included ? included.filter((r) => !r.flagged_for_review).length : null,
    Review: pending,
  };
}

/** The item key a result is decided under. */
export const matchKey = (m: Pick<CompanyMatch, "company_id" | "activity_id">) => `${m.company_id}:${m.activity_id}`;
