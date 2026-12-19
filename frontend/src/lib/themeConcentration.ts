/** Pure deterministic cross-theme portfolio concentration calculation (AC-10).
 * Deduplicated mode counts each overlapping issuer at most once and caps combined revenue exposure at 100%,
 * while preserving unquantified weight explicitly in the denominator (never imputing 0%).
 */

type ConcentrationStatus = "verified" | "not_disclosed" | "not_yet_run" | "failed";

export interface ConcentrationHolding {
  company_id: string;
  name?: string;
  weight_pct: number;
}

export interface ConcentrationExposure {
  theme_id: string;
  theme_name?: string;
  company_id: string;
  exposure_pct: number | null;
  status?: ConcentrationStatus;
}

interface ThemeBreakdown {
  theme_id: string;
  theme_name: string;
  matched_issuers: number;
  holding_weight_pct: number;
  revenue_weighted_pct: number;
  unquantified_weight_pct: number;
}

interface OverlappingHolding {
  company_id: string;
  name: string;
  weight_pct: number;
  themes: string[];
  raw_exposure_sum_pct: number;
  capped_exposure_pct: number;
}

interface ThemeConcentrationSummary {
  total_portfolio_weight_pct: number;
  quantified_weight_pct: number;
  unquantified_weight_pct: number;
  deduplicated_holding_weight_pct: number;
  raw_sum_holding_weight_pct: number;
  deduplicated_revenue_weighted_pct: number;
  raw_sum_revenue_weighted_pct: number;
  overlap_count: number;
  overlapping_issuers: OverlappingHolding[];
  per_theme: ThemeBreakdown[];
}

function round4(n: number): number {
  return Math.round(n * 10000) / 10000;
}

export function computeThemeConcentration(
  holdings: ConcentrationHolding[],
  exposures: ConcentrationExposure[],
): ThemeConcentrationSummary {
  const holdingById = new Map<string, { company_id: string; name: string; weight_pct: number }>();
  for (const h of holdings) {
    const prev = holdingById.get(h.company_id);
    if (!prev) {
      holdingById.set(h.company_id, {
        company_id: h.company_id,
        name: h.name || h.company_id,
        weight_pct: h.weight_pct,
      });
    } else {
      holdingById.set(h.company_id, {
        company_id: h.company_id,
        name: prev.name || h.name || h.company_id,
        weight_pct: Math.min(100, round4(prev.weight_pct + h.weight_pct)),
      });
    }
  }

  let totalWeight = 0;
  for (const h of holdingById.values()) totalWeight += h.weight_pct;

  const themeNames = new Map<string, string>();
  const themeCompanyMap = new Map<string, Map<string, ConcentrationExposure>>();
  const companyThemeMap = new Map<string, Map<string, ConcentrationExposure>>();

  for (const exp of exposures) {
    if (!holdingById.has(exp.company_id)) continue;
    const tName = exp.theme_name || themeNames.get(exp.theme_id) || exp.theme_id;
    themeNames.set(exp.theme_id, tName);
    let byCompany = themeCompanyMap.get(exp.theme_id);
    if (!byCompany) {
      byCompany = new Map();
      themeCompanyMap.set(exp.theme_id, byCompany);
    }
    byCompany.set(exp.company_id, exp);

    let byTheme = companyThemeMap.get(exp.company_id);
    if (!byTheme) {
      byTheme = new Map();
      companyThemeMap.set(exp.company_id, byTheme);
    }
    byTheme.set(exp.theme_id, exp);
  }

  const perTheme: ThemeBreakdown[] = [];
  let rawHoldingSum = 0;
  let rawRevSum = 0;

  for (const themeId of [...themeCompanyMap.keys()].sort()) {
    const byCompany = themeCompanyMap.get(themeId)!;
    let matched = 0;
    let tHolding = 0;
    let tRev = 0;
    let tUnquant = 0;
    for (const [cid, exp] of byCompany.entries()) {
      const w = holdingById.get(cid)!.weight_pct;
      const st = exp.status ?? "verified";
      if (st === "verified" && exp.exposure_pct !== null) {
        if (exp.exposure_pct > 0) {
          matched += 1;
          tHolding += w;
          tRev += w * (exp.exposure_pct / 100);
        }
      } else {
        tUnquant += w;
      }
    }
    rawHoldingSum += tHolding;
    rawRevSum += tRev;
    perTheme.push({
      theme_id: themeId,
      theme_name: themeNames.get(themeId) ?? themeId,
      matched_issuers: matched,
      holding_weight_pct: round4(tHolding),
      revenue_weighted_pct: round4(tRev),
      unquantified_weight_pct: round4(tUnquant),
    });
  }

  let dedupHolding = 0;
  let dedupRev = 0;
  let quantifiedWeight = 0;
  let unquantifiedWeight = 0;
  const overlapping: OverlappingHolding[] = [];

  for (const [cid, h] of holdingById.entries()) {
    const list = [...(companyThemeMap.get(cid)?.values() ?? [])];
    const verified = list.filter((e) => (e.status ?? "verified") === "verified" && e.exposure_pct !== null);
    const positive = verified.filter((e) => (e.exposure_pct ?? 0) > 0);

    if (verified.length > 0) {
      quantifiedWeight += h.weight_pct;
    } else {
      unquantifiedWeight += h.weight_pct;
    }

    if (positive.length > 0) {
      dedupHolding += h.weight_pct;
      const rawExpSum = positive.reduce((acc, e) => acc + (e.exposure_pct ?? 0), 0);
      const cappedExp = Math.min(100, rawExpSum);
      dedupRev += h.weight_pct * (cappedExp / 100);
      if (positive.length >= 2) {
        overlapping.push({
          company_id: cid,
          name: h.name,
          weight_pct: round4(h.weight_pct),
          themes: positive.map((e) => themeNames.get(e.theme_id) ?? e.theme_id).sort(),
          raw_exposure_sum_pct: Math.round(rawExpSum * 100) / 100,
          capped_exposure_pct: Math.round(cappedExp * 100) / 100,
        });
      }
    }
  }

  overlapping.sort((a, b) => b.weight_pct - a.weight_pct || a.company_id.localeCompare(b.company_id));

  return {
    total_portfolio_weight_pct: round4(totalWeight),
    quantified_weight_pct: round4(quantifiedWeight),
    unquantified_weight_pct: round4(unquantifiedWeight),
    deduplicated_holding_weight_pct: round4(dedupHolding),
    raw_sum_holding_weight_pct: round4(rawHoldingSum),
    deduplicated_revenue_weighted_pct: round4(dedupRev),
    raw_sum_revenue_weighted_pct: round4(rawRevSum),
    overlap_count: overlapping.length,
    overlapping_issuers: overlapping,
    per_theme: perTheme,
  };
}
