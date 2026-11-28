/**
 * Pure-logic helpers for StewardIQ Workspace 2: Cross-Portfolio Risk Monitor (Feature F21).
 * Strictly EUR-only (Rule R5), deterministic math (Rule R2), and R8 barrier polarity (H=High feasibility, L=Low feasibility).
 */

export type ChartType = "bar" | "stacked" | "bubble" | "heatmap" | "pareto" | "donut" | "trend";

export type ChartSpec = {
  chart_type: ChartType;
  title: string;
  subtitle?: string;
  currency: "EUR";
  x_field: string;
  y_field: string;
  color_field?: string | null;
  size_field?: string | null;
  x_label?: string;
  y_label?: string;
  unit?: string;
  as_of_date?: string | null;
  coverage_pct?: number | null;
  metric?: string | null;
  group_by?: string | null;
  cli_command?: string | null;
  data: Record<string, unknown>[];
};

export type ProgrammeId = "climate" | "nature" | "governance" | "ai" | "supply_chain" | "norm_violations";

export const PROGRAMME_IDS: readonly ProgrammeId[] = [
  "climate",
  "nature",
  "governance",
  "ai",
  "supply_chain",
  "norm_violations",
];

export const PROGRAMME_LABELS: Record<ProgrammeId, string> = {
  climate: "Climate & Transition",
  nature: "Nature & Biodiversity",
  governance: "Corporate Governance",
  ai: "AI & Digital Ethics",
  supply_chain: "Supply Chain Human Rights",
  norm_violations: "Norm Violations",
};

export type PortfolioMonitorIssuer = {
  company_id: string;
  issuer_name: string;
  lei?: string | null;
  isin?: string | null;
  sector: string;
  region: string;
  aggregated_eur: number;
  equity_eur: number;
  fixed_income_eur: number;
  portfolios_holding: number;
  portfolio_ids?: string[];
  waci_tco2e_per_eur_m: number | null;
  financed_emissions_ktco2e: number;
  walk_talk_gap: number;
  composite_risk_score: number | null;
  coverage_tier?: string | null;
  current_escalation_step?: number | null;
  is_critical_hotspot?: boolean;
  climate_gap?: number;
  nature_gap?: number;
  governance_gap?: number;
  ai_gap?: number;
  supply_chain_gap?: number;
  norm_severity?: number;
  programme_gaps?: Partial<Record<ProgrammeId, number>>;
};

export type PortfolioMonitorKpis = {
  total_aum_eur: number;
  equity_eur: number;
  fixed_income_eur: number;
  total_financed_emissions_ktco2e: number;
  weighted_waci_tco2e_per_eur_m: number;
  hotspot_count: number;
  avg_walk_talk_gap: number;
  coverage_pct: number;
  issuer_count: number;
};

export type PortfolioMonitorFilter = {
  portfolioId?: string | null;
  assetClass?: "all" | "equity" | "fixed_income";
  sector?: string | null;
  region?: string | null;
  hotspotsOnly?: boolean;
  programmeId?: ProgrammeId | null;
  minProgrammeGap?: number;
  search?: string;
};

export type RiskZone = "Hot-Spot" | "Watch" | "Aligned";

export type LedgerSortKey =
  | "exposure_eur"
  | "financed_emissions"
  | "waci"
  | "composite_risk"
  | "walk_talk_gap"
  | "issuer_name";

export type HeatmapMode = "sector_programme" | "region_programme" | "sector_barrier" | "issuer_programme";

export type RegionBarrierCell = {
  sector: string;
  jurisdiction: string;
  category: string;
  rating: "H" | "M" | "L" | string;
  confidence?: string | null;
};

export type PinnedChart = {
  id: string;
  pinnedAt: string;
  spec: ChartSpec;
};

export const HOTSPOT_EUR_THRESHOLD = 105_000_000;
export const WATCH_EUR_THRESHOLD = 28_000_000;
export const HOTSPOT_RISK_THRESHOLD = 72;
export const WATCH_WALK_TALK_THRESHOLD = 15;

export function formatEur(amount: number, compact = true): string {
  const safe = Number.isFinite(amount) ? amount : 0;
  if (!compact) {
    return `€${Math.round(safe).toLocaleString("en-US")}`;
  }
  const abs = Math.abs(safe);
  const sign = safe < 0 ? "-" : "";
  if (abs >= 1_000_000_000) return `${sign}€${(abs / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${sign}€${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}€${(abs / 1_000).toFixed(1)}K`;
  return `${sign}€${abs.toFixed(0)}`;
}

export function classifyRiskZone(issuer: {
  aggregated_eur: number;
  composite_risk_score: number | null;
  walk_talk_gap?: number;
}): RiskZone {
  const eur = Number.isFinite(issuer.aggregated_eur) ? issuer.aggregated_eur : 0;
  const risk = issuer.composite_risk_score != null && Number.isFinite(issuer.composite_risk_score)
    ? issuer.composite_risk_score
    : 0;
  const gap = Number.isFinite(issuer.walk_talk_gap ?? 0) ? (issuer.walk_talk_gap ?? 0) : 0;
  if (eur >= HOTSPOT_EUR_THRESHOLD && risk >= HOTSPOT_RISK_THRESHOLD) {
    return "Hot-Spot";
  }
  if (eur >= WATCH_EUR_THRESHOLD && (risk >= 50 || gap >= WATCH_WALK_TALK_THRESHOLD)) {
    return "Watch";
  }
  if (risk >= HOTSPOT_RISK_THRESHOLD || gap >= WATCH_WALK_TALK_THRESHOLD) {
    return "Watch";
  }
  return "Aligned";
}

export function getProgrammeScore(issuer: PortfolioMonitorIssuer, programmeId: ProgrammeId): number {
  const fromMap = issuer.programme_gaps?.[programmeId];
  if (typeof fromMap === "number" && Number.isFinite(fromMap)) return fromMap;
  switch (programmeId) {
    case "climate":
      return Number.isFinite(issuer.climate_gap) ? (issuer.climate_gap as number) : 0;
    case "nature":
      return Number.isFinite(issuer.nature_gap) ? (issuer.nature_gap as number) : 0;
    case "governance":
      return Number.isFinite(issuer.governance_gap) ? (issuer.governance_gap as number) : 0;
    case "ai":
      return Number.isFinite(issuer.ai_gap) ? (issuer.ai_gap as number) : 0;
    case "supply_chain":
      return Number.isFinite(issuer.supply_chain_gap) ? (issuer.supply_chain_gap as number) : 0;
    case "norm_violations":
      return Number.isFinite(issuer.norm_severity) ? (issuer.norm_severity as number) : 0;
  }
}

export function computeMonitorKpis(issuers: PortfolioMonitorIssuer[]): PortfolioMonitorKpis {
  if (issuers.length === 0) {
    return {
      total_aum_eur: 0,
      equity_eur: 0,
      fixed_income_eur: 0,
      total_financed_emissions_ktco2e: 0,
      weighted_waci_tco2e_per_eur_m: 0,
      hotspot_count: 0,
      avg_walk_talk_gap: 0,
      coverage_pct: 0,
      issuer_count: 0,
    };
  }
  let totalAum = 0;
  let equityEur = 0;
  let fixedIncomeEur = 0;
  let totalEmissions = 0;
  let waciWeighted = 0;
  let waciCoveredEur = 0;
  let hotspotCount = 0;
  let walkTalkSum = 0;

  for (const row of issuers) {
    const eur = Number.isFinite(row.aggregated_eur) ? row.aggregated_eur : 0;
    totalAum += eur;
    equityEur += Number.isFinite(row.equity_eur) ? row.equity_eur : 0;
    fixedIncomeEur += Number.isFinite(row.fixed_income_eur) ? row.fixed_income_eur : 0;
    totalEmissions += Number.isFinite(row.financed_emissions_ktco2e) ? row.financed_emissions_ktco2e : 0;
    if (row.waci_tco2e_per_eur_m != null && Number.isFinite(row.waci_tco2e_per_eur_m) && eur > 0) {
      waciWeighted += eur * row.waci_tco2e_per_eur_m;
      waciCoveredEur += eur;
    }
    if (row.is_critical_hotspot || classifyRiskZone(row) === "Hot-Spot") {
      hotspotCount += 1;
    }
    walkTalkSum += Math.max(0, Number.isFinite(row.walk_talk_gap) ? row.walk_talk_gap : 0);
  }

  return {
    total_aum_eur: Math.round(totalAum * 100) / 100,
    equity_eur: Math.round(equityEur * 100) / 100,
    fixed_income_eur: Math.round(fixedIncomeEur * 100) / 100,
    total_financed_emissions_ktco2e: Math.round(totalEmissions * 100) / 100,
    weighted_waci_tco2e_per_eur_m: waciCoveredEur > 0 ? Math.round((waciWeighted / waciCoveredEur) * 100) / 100 : 0,
    hotspot_count: hotspotCount,
    avg_walk_talk_gap: Math.round((walkTalkSum / issuers.length) * 100) / 100,
    coverage_pct: totalAum > 0 ? Math.round((waciCoveredEur / totalAum) * 10000) / 100 : 0,
    issuer_count: issuers.length,
  };
}

export function filterIssuers(
  issuers: PortfolioMonitorIssuer[],
  filter: PortfolioMonitorFilter,
): PortfolioMonitorIssuer[] {
  const needle = (filter.search ?? "").trim().toLowerCase();
  const sectorNeedle = filter.sector?.trim().toLowerCase() ?? "";
  const regionNeedle = filter.region?.trim().toLowerCase() ?? "";

  return issuers.filter((row) => {
    if (filter.portfolioId && !(row.portfolio_ids ?? []).includes(filter.portfolioId)) {
      return false;
    }
    if (filter.assetClass === "equity" && !(row.equity_eur > 0)) {
      return false;
    }
    if (filter.assetClass === "fixed_income" && !(row.fixed_income_eur > 0)) {
      return false;
    }
    if (sectorNeedle && row.sector.toLowerCase() !== sectorNeedle) {
      return false;
    }
    if (regionNeedle && row.region.toLowerCase() !== regionNeedle) {
      return false;
    }
    if (filter.hotspotsOnly && !(row.is_critical_hotspot || classifyRiskZone(row) === "Hot-Spot")) {
      return false;
    }
    if (filter.programmeId) {
      const score = getProgrammeScore(row, filter.programmeId);
      const minGap = filter.minProgrammeGap ?? 1;
      if (score < minGap) return false;
    }
    if (needle) {
      const hay = `${row.issuer_name} ${row.sector} ${row.region} ${row.isin ?? ""} ${row.lei ?? ""}`.toLowerCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}

export function sortLedger(
  issuers: PortfolioMonitorIssuer[],
  sortBy: LedgerSortKey,
  direction: "asc" | "desc" = "desc",
): PortfolioMonitorIssuer[] {
  const mult = direction === "asc" ? 1 : -1;
  return [...issuers].sort((a, b) => {
    if (sortBy === "issuer_name") {
      return mult * a.issuer_name.localeCompare(b.issuer_name);
    }
    const val = (row: PortfolioMonitorIssuer): number => {
      switch (sortBy) {
        case "exposure_eur":
          return row.aggregated_eur;
        case "financed_emissions":
          return row.financed_emissions_ktco2e;
        case "waci":
          return row.waci_tco2e_per_eur_m ?? -1;
        case "composite_risk":
          return row.composite_risk_score ?? -1;
        case "walk_talk_gap":
          return row.walk_talk_gap;
      }
    };
    return mult * (val(a) - val(b));
  });
}

export type ProgrammeRadarEntry = {
  programmeId: ProgrammeId;
  label: string;
  avgGap: number;
  flaggedCount: number;
  topIssuers: { company_id: string; issuer_name: string; score: number; aggregated_eur: number }[];
};

export function computeProgrammeGapRadar(issuers: PortfolioMonitorIssuer[]): ProgrammeRadarEntry[] {
  return PROGRAMME_IDS.map((pid) => {
    const scored = issuers
      .map((i) => ({ issuer: i, score: getProgrammeScore(i, pid) }))
      .filter((x) => x.score > 0);
    const avgGap =
      scored.length > 0 ? Math.round((scored.reduce((s, x) => s + x.score, 0) / scored.length) * 100) / 100 : 0;
    const flaggedCount = scored.filter((x) => x.score >= 60).length;
    const topIssuers = [...scored]
      .sort((a, b) => b.score - a.score)
      .slice(0, 5)
      .map((x) => ({
        company_id: x.issuer.company_id,
        issuer_name: x.issuer.issuer_name,
        score: x.score,
        aggregated_eur: x.issuer.aggregated_eur,
      }));
    return { programmeId: pid, label: PROGRAMME_LABELS[pid], avgGap, flaggedCount, topIssuers };
  });
}

/**
 * Rule R8 Transition Barrier Polarity Lock:
 * H = High feasibility (low structural barrier) -> emerald
 * M = Moderate feasibility -> amber
 * L = Low feasibility (high structural barrier) -> rose
 */
export function formatBarrierPolarity(rating: string): {
  rating: "H" | "M" | "L" | "N/A";
  label: string;
  isLowFeasibility: boolean;
  tone: "emerald" | "amber" | "rose" | "slate";
} {
  const code = rating.trim().toUpperCase();
  if (code === "H") {
    return {
      rating: "H",
      label: "High feasibility (low structural barrier)",
      isLowFeasibility: false,
      tone: "emerald",
    };
  }
  if (code === "M") {
    return {
      rating: "M",
      label: "Moderate feasibility",
      isLowFeasibility: false,
      tone: "amber",
    };
  }
  if (code === "L") {
    return {
      rating: "L",
      label: "Low feasibility (high structural barrier)",
      isLowFeasibility: true,
      tone: "rose",
    };
  }
  return { rating: "N/A", label: "Unrated", isLowFeasibility: false, tone: "slate" };
}

export type HeatmapCell = {
  row: string;
  col: string;
  value: number;
  label: string;
  rating?: "H" | "M" | "L" | "N/A";
};

export function buildHeatmapMatrix(
  issuers: PortfolioMonitorIssuer[],
  mode: HeatmapMode,
  barriers: RegionBarrierCell[] = [],
): { rows: string[]; cols: string[]; cells: HeatmapCell[] } {
  if (mode === "sector_barrier") {
    const rows = [...new Set(barriers.map((b) => b.sector))].sort();
    const cols = [...new Set(barriers.map((b) => `${b.jurisdiction} · ${b.category}`))].sort();
    const scoreMap: Record<string, number> = { H: 85, M: 50, L: 15 };
    const cells: HeatmapCell[] = barriers.map((b) => {
      const pol = formatBarrierPolarity(b.rating);
      return {
        row: b.sector,
        col: `${b.jurisdiction} · ${b.category}`,
        value: scoreMap[pol.rating] ?? 0,
        label: `${pol.rating}: ${pol.label}`,
        rating: pol.rating,
      };
    });
    return { rows, cols, cells };
  }

  if (mode === "issuer_programme") {
    const top = sortLedger(issuers, "exposure_eur", "desc").slice(0, 12);
    const rows = top.map((i) => i.issuer_name);
    const cols = PROGRAMME_IDS.map((pid) => PROGRAMME_LABELS[pid]);
    const cells: HeatmapCell[] = [];
    for (const issuer of top) {
      for (const pid of PROGRAMME_IDS) {
        const val = getProgrammeScore(issuer, pid);
        cells.push({ row: issuer.issuer_name, col: PROGRAMME_LABELS[pid], value: val, label: `${val.toFixed(0)}/100` });
      }
    }
    return { rows, cols, cells };
  }

  const groupField = mode === "region_programme" ? "region" : "sector";
  const rows = [...new Set(issuers.map((i) => i[groupField] || "Unclassified"))].sort();
  const cols = PROGRAMME_IDS.map((pid) => PROGRAMME_LABELS[pid]);
  const cells: HeatmapCell[] = [];
  for (const r of rows) {
    const members = issuers.filter((i) => (i[groupField] || "Unclassified") === r);
    for (const pid of PROGRAMME_IDS) {
      const vals = members.map((m) => getProgrammeScore(m, pid));
      const avg = vals.length > 0 ? Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 10) / 10 : 0;
      cells.push({ row: r, col: PROGRAMME_LABELS[pid], value: avg, label: `${avg.toFixed(1)}` });
    }
  }
  return { rows, cols, cells };
}

export function escapeCsvCell(value: unknown): string {
  const s = value == null ? "" : String(value);
  if (/[",\r\n]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export function buildLedgerCsv(issuers: PortfolioMonitorIssuer[]): string {
  const headers = [
    "company_id",
    "issuer_name",
    "sector",
    "region",
    "aggregated_eur",
    "equity_eur",
    "fixed_income_eur",
    "financed_emissions_ktco2e",
    "waci_tco2e_per_eur_m",
    "walk_talk_gap",
    "composite_risk_score",
    "risk_zone",
  ];
  const lines = [headers.join(",")];
  for (const row of issuers) {
    const vals = [
      row.company_id,
      row.issuer_name,
      row.sector,
      row.region,
      row.aggregated_eur,
      row.equity_eur,
      row.fixed_income_eur,
      row.financed_emissions_ktco2e,
      row.waci_tco2e_per_eur_m ?? "",
      row.walk_talk_gap,
      row.composite_risk_score ?? "",
      classifyRiskZone(row),
    ];
    lines.push(vals.map(escapeCsvCell).join(","));
  }
  return lines.join("\r\n");
}

export function pinChartToCanvas<T extends Record<string, unknown>>(
  pinned: readonly T[],
  specOrItem: ChartSpec | Record<string, unknown>,
  id?: string,
): (PinnedChart | Record<string, unknown>)[] {
  if ("spec" in specOrItem || !("chart_type" in specOrItem)) {
    const item = specOrItem as Record<string, unknown>;
    const nextId = id ?? String(item.id ?? `pin_${pinned.length + 1}`);
    if (pinned.some((p) => String(p.id ?? "") === nextId)) return [...pinned];
    return [...pinned, { ...item, id: nextId, pinnedAt: item.pinnedAt ?? new Date().toISOString() }];
  }
  const spec = specOrItem as ChartSpec;
  const nextId = id ?? `pin_${pinned.length + 1}_${spec.chart_type}`;
  if (pinned.some((p) => String(p.id ?? "") === nextId)) {
    return [...pinned];
  }
  return [...pinned, { id: nextId, pinnedAt: new Date().toISOString(), spec }];
}

export function unpinChart<T extends Record<string, unknown>>(pinned: readonly T[], id: string): T[] {
  return pinned.filter((p) => String(p.id ?? "") !== id);
}

export const pinVisual = pinChartToCanvas;
export const unpinVisual = unpinChart;
export function clearPinnedVisuals(): PinnedChart[] {
  return [];
}

function _num(row: Record<string, unknown>, ...keys: string[]): number {
  for (const k of keys) {
    const v = row[k];
    if (typeof v === "number" && Number.isFinite(v)) return v;
  }
  return 0;
}

function _str(row: Record<string, unknown>, ...keys: string[]): string {
  for (const k of keys) {
    const v = row[k];
    if (typeof v === "string" && v.length > 0) return v;
  }
  return "";
}

export function classifyIssuerStatus(
  issuer: Record<string, unknown>,
  opts?: { singleFund?: boolean },
): "HOT-SPOT" | "WATCH" | "ALIGNED" {
  const eur = _num(issuer, "aggregatedEur", "aggregated_eur", "exposureEur", "exposure_eur");
  const risk = _num(issuer, "compositeRisk", "composite_risk_score", "composite_risk");
  const gap = _num(issuer, "walkTalkGap", "walk_talk_gap");
  const eurThreshold = opts?.singleFund ? WATCH_EUR_THRESHOLD : HOTSPOT_EUR_THRESHOLD;
  if (eur >= eurThreshold && risk >= HOTSPOT_RISK_THRESHOLD) {
    return "HOT-SPOT";
  }
  if (risk >= 50 || gap >= WATCH_WALK_TALK_THRESHOLD) {
    return "WATCH";
  }
  return "ALIGNED";
}

export function computePortfolioKpis(
  issuers: readonly Record<string, unknown>[],
  opts?: Record<string, unknown>,
): Record<string, unknown> {
  const singleFund = Boolean(opts?.singleFund || (opts?.scope && opts.scope !== "all"));
  if (issuers.length === 0) {
    return {
      currency: "EUR",
      aggregatedExposureEur: 0,
      aggregated_exposure_eur: 0,
      total_aum_eur: 0,
      equity_eur: 0,
      fixed_income_eur: 0,
      total_financed_emissions_ktco2e: 0,
      financedEmissionsKt: 0,
      weighted_waci_tco2e_per_eur_m: 0,
      weightedWaci: 0,
      criticalHotspotsCount: 0,
      critical_hotspots_count: 0,
      hotspot_count: 0,
      avg_walk_talk_gap: 0,
      coverage_pct: 0,
      issuer_count: 0,
    };
  }
  let totalEur = 0;
  let equityEur = 0;
  let fixedIncomeEur = 0;
  let totalEmissions = 0;
  let waciWeighted = 0;
  let waciCoveredEur = 0;
  let hotspotCount = 0;
  let gapSum = 0;

  for (const row of issuers) {
    const eur = _num(row, "aggregatedEur", "aggregated_eur", "exposureEur", "exposure_eur");
    const eq = _num(row, "equityEur", "equity_eur");
    const fi = _num(row, "fixedIncomeEur", "fixed_income_eur");
    const em = _num(row, "financedEmissionsKt", "financed_emissions_ktco2e");
    const waci = row.waci ?? row.waci_tco2e_per_eur_m;
    const gap = _num(row, "walkTalkGap", "walk_talk_gap");
    totalEur += eur;
    equityEur += eq;
    fixedIncomeEur += fi;
    totalEmissions += em;
    if (typeof waci === "number" && Number.isFinite(waci) && eur > 0) {
      waciWeighted += eur * waci;
      waciCoveredEur += eur;
    }
    if (row.is_critical_hotspot === true || classifyIssuerStatus(row, { singleFund }) === "HOT-SPOT") {
      hotspotCount += 1;
    }
    gapSum += Math.max(0, gap);
  }

  const roundedTotal = Math.round(totalEur * 100) / 100;
  const weightedWaci = waciCoveredEur > 0 ? Math.round((waciWeighted / waciCoveredEur) * 100) / 100 : 0;
  return {
    currency: "EUR",
    aggregatedExposureEur: roundedTotal,
    aggregated_exposure_eur: roundedTotal,
    total_aum_eur: roundedTotal,
    equity_eur: Math.round(equityEur * 100) / 100,
    fixed_income_eur: Math.round(fixedIncomeEur * 100) / 100,
    total_financed_emissions_ktco2e: Math.round(totalEmissions * 100) / 100,
    financedEmissionsKt: Math.round(totalEmissions * 100) / 100,
    weighted_waci_tco2e_per_eur_m: weightedWaci,
    weightedWaci,
    criticalHotspotsCount: hotspotCount,
    critical_hotspots_count: hotspotCount,
    hotspot_count: hotspotCount,
    avg_walk_talk_gap: Math.round((gapSum / issuers.length) * 100) / 100,
    coverage_pct: totalEur > 0 ? Math.round((waciCoveredEur / totalEur) * 10000) / 100 : 0,
    issuer_count: issuers.length,
  };
}

export function clearCrossFilter(state: Record<string, unknown>): Record<string, unknown> {
  return {
    ...state,
    crossFilter: null,
    sector: null,
    region: null,
    programmeId: null,
  };
}

export function searchRiskLedger<T extends Record<string, unknown>>(issuers: readonly T[], query: string): T[] {
  const needle = (query ?? "").trim().toLowerCase();
  if (!needle) return [...issuers];
  return issuers.filter((row) => {
    const hay = [
      _str(row, "issuerName", "issuer_name", "name"),
      _str(row, "sector"),
      _str(row, "region"),
      _str(row, "ticker"),
      _str(row, "isin"),
      _str(row, "lei"),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(needle);
  });
}

export function filterMonitorIssuers<T extends Record<string, unknown>>(
  issuers: readonly T[],
  filters: Record<string, unknown> | string = {},
): T[] {
  if (typeof filters === "string") {
    return searchRiskLedger(issuers, filters);
  }
  const portfolio = String(filters.portfolio ?? filters.portfolioId ?? "all");
  const assetClass = String(filters.assetClass ?? "all");
  const hotspotsOnly = Boolean(filters.hotspotsOnly);
  const cross = filters.crossFilter as { dimension?: string; value?: string } | null | undefined;
  const sectorFilter = String(
    (cross?.dimension === "sector" ? cross.value : filters.sector) ?? "",
  ).trim().toLowerCase();
  const regionFilter = String(
    (cross?.dimension === "region" ? cross.value : filters.region) ?? "",
  ).trim().toLowerCase();
  const search = String(filters.search ?? "").trim().toLowerCase();

  return issuers.filter((row) => {
    if (portfolio && portfolio !== "all") {
      const pid = _str(row, "portfolioId", "portfolio_id");
      const pids = Array.isArray(row.portfolio_ids) ? (row.portfolio_ids as string[]) : [];
      if (pid !== portfolio && !pids.includes(portfolio)) return false;
    }
    if (assetClass === "equity" && !(_num(row, "equityEur", "equity_eur") > 0)) return false;
    if (assetClass === "fixed_income" && !(_num(row, "fixedIncomeEur", "fixed_income_eur") > 0)) return false;
    if (sectorFilter && _str(row, "sector").toLowerCase() !== sectorFilter) return false;
    if (regionFilter && _str(row, "region").toLowerCase() !== regionFilter) return false;
    if (hotspotsOnly && classifyIssuerStatus(row) !== "HOT-SPOT") return false;
    if (search) {
      const hay = [
        _str(row, "issuerName", "issuer_name"),
        _str(row, "sector"),
        _str(row, "region"),
        _str(row, "isin"),
        _str(row, "lei"),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });
}

export function rankByProgramme<T extends Record<string, unknown>>(
  issuers: readonly T[],
  programmeId: string,
): T[] {
  const scoreOf = (row: Record<string, unknown>): number => {
    if (programmeId === "norm_violations") {
      const sev = _num(row, "normSeverity", "norm_severity");
      if (sev > 0) return sev;
    }
    const gaps = (row.programmeGaps ?? row.programme_gaps) as Record<string, number> | undefined;
    if (gaps && typeof gaps[programmeId] === "number" && Number.isFinite(gaps[programmeId])) {
      return gaps[programmeId];
    }
    return _num(row, `${programmeId}_gap`, `${programmeId}Gap`);
  };
  return [...issuers].sort((a, b) => scoreOf(b) - scoreOf(a));
}

export function buildHeatmap(
  issuers: readonly Record<string, unknown>[],
  mode: string,
): { mode: string; rows: string[]; cols: string[]; cells: HeatmapCell[] } {
  if (mode === "regionBarrier" || mode === "sector_barrier") {
    const regions = ["EU", "US", "China"];
    const sectors = [...new Set(issuers.map((i) => _str(i, "sector") || "Unclassified"))].sort();
    const scoreMap: Record<string, number> = { H: 85, M: 50, L: 15 };
    const cells: HeatmapCell[] = [];
    for (const sector of sectors) {
      const sample = issuers.find((i) => _str(i, "sector") === sector);
      const barriers = (sample?.barriers ?? {}) as Record<string, string>;
      for (const reg of regions) {
        const pol = formatBarrierPolarity(String(barriers[reg] ?? "M"));
        cells.push({
          row: sector,
          col: reg,
          value: scoreMap[pol.rating] ?? 50,
          label: `${pol.rating}: ${pol.label}`,
          rating: pol.rating,
        });
      }
    }
    return { mode, rows: sectors, cols: regions, cells };
  }
  if (mode === "issuerPortfolio") {
    const rows = issuers.map((i) => _str(i, "issuerName", "issuer_name"));
    const cols = [...new Set(issuers.map((i) => _str(i, "portfolioId", "portfolio_id") || "house"))];
    const cells: HeatmapCell[] = [];
    for (const i of issuers) {
      const pid = _str(i, "portfolioId", "portfolio_id") || "house";
      const eur = _num(i, "aggregatedEur", "aggregated_eur");
      cells.push({ row: _str(i, "issuerName", "issuer_name"), col: pid, value: eur, label: formatEur(eur) });
    }
    return { mode, rows, cols, cells };
  }
  if (mode === "portfolioRisk") {
    const portfolios = [...new Set(issuers.map((i) => _str(i, "portfolioId", "portfolio_id") || "house"))];
    const cols = ["Composite Risk", "Walk-Talk Gap", "WACI"];
    const cells: HeatmapCell[] = [];
    for (const p of portfolios) {
      const members = issuers.filter((i) => (_str(i, "portfolioId", "portfolio_id") || "house") === p);
      const avgRisk = members.reduce((s, m) => s + _num(m, "compositeRisk", "composite_risk_score"), 0) / Math.max(1, members.length);
      const avgGap = members.reduce((s, m) => s + _num(m, "walkTalkGap", "walk_talk_gap"), 0) / Math.max(1, members.length);
      const avgWaci = members.reduce((s, m) => s + _num(m, "waci", "waci_tco2e_per_eur_m"), 0) / Math.max(1, members.length);
      cells.push(
        { row: p, col: "Composite Risk", value: Math.round(avgRisk * 10) / 10, label: avgRisk.toFixed(1) },
        { row: p, col: "Walk-Talk Gap", value: Math.round(avgGap * 10) / 10, label: avgGap.toFixed(1) },
        { row: p, col: "WACI", value: Math.round(avgWaci * 10) / 10, label: avgWaci.toFixed(1) },
      );
    }
    return { mode, rows: portfolios, cols, cells };
  }
  // sectorProgramme / default
  const sectors = [...new Set(issuers.map((i) => _str(i, "sector") || "Unclassified"))].sort();
  const cols = [...PROGRAMME_IDS];
  const cells: HeatmapCell[] = [];
  for (const sector of sectors) {
    const members = issuers.filter((i) => (_str(i, "sector") || "Unclassified") === sector);
    for (const pid of PROGRAMME_IDS) {
      const avg =
        members.reduce((s, m) => {
          const gaps = (m.programmeGaps ?? m.programme_gaps) as Record<string, number> | undefined;
          return s + (gaps?.[pid] ?? 0);
        }, 0) / Math.max(1, members.length);
      cells.push({ row: sector, col: pid, value: Math.round(avg * 10) / 10, label: avg.toFixed(1) });
    }
  }
  return { mode, rows: sectors, cols, cells };
}

export function sortRiskLedger<T extends Record<string, unknown>>(
  issuers: readonly T[],
  sortBy: string,
  direction: "asc" | "desc" = "desc",
): T[] {
  const mult = direction === "asc" ? 1 : -1;
  const val = (row: Record<string, unknown>): number => {
    switch (sortBy) {
      case "composite":
      case "composite_risk":
        return _num(row, "compositeRisk", "composite_risk_score");
      case "exposure":
      case "exposure_eur":
        return _num(row, "aggregatedEur", "aggregated_eur");
      case "financedEmissions":
      case "financed_emissions":
        return _num(row, "financedEmissionsKt", "financed_emissions_ktco2e");
      case "walkTalkGap":
      case "walk_talk_gap":
        return _num(row, "walkTalkGap", "walk_talk_gap");
      case "waci":
        return _num(row, "waci", "waci_tco2e_per_eur_m");
      default:
        return _num(row, "aggregatedEur", "aggregated_eur");
    }
  };
  return [...issuers].sort((a, b) => {
    if (sortBy === "issuer_name") {
      return mult * _str(a, "issuerName", "issuer_name").localeCompare(_str(b, "issuerName", "issuer_name"));
    }
    return mult * (val(a) - val(b));
  });
}

export function exportRiskLedgerCsv(issuers: readonly Record<string, unknown>[]): string {
  const headers = [
    "company_uuid",
    "issuer_name",
    "sector",
    "region",
    "exposure_eur",
    "currency",
    "equity_eur",
    "fixed_income_eur",
    "financed_emissions_ktco2e",
    "waci_tco2e_per_eur_m",
    "walk_talk_gap",
    "composite_risk_score",
    "risk_status",
  ];
  const lines = [headers.join(",")];
  for (const row of issuers) {
    const vals = [
      _str(row, "companyUuid", "company_id", "company_uuid"),
      _str(row, "issuerName", "issuer_name"),
      _str(row, "sector"),
      _str(row, "region"),
      _num(row, "aggregatedEur", "aggregated_eur"),
      "EUR",
      _num(row, "equityEur", "equity_eur"),
      _num(row, "fixedIncomeEur", "fixed_income_eur"),
      _num(row, "financedEmissionsKt", "financed_emissions_ktco2e"),
      _num(row, "waci", "waci_tco2e_per_eur_m"),
      _num(row, "walkTalkGap", "walk_talk_gap"),
      _num(row, "compositeRisk", "composite_risk_score"),
      classifyIssuerStatus(row),
    ];
    lines.push(vals.map(escapeCsvCell).join(","));
  }
  return lines.join("\r\n");
}

export function buildWarRoomDeepLink(companyUuid: string, programmeId?: string): string {
  const base = `#/stewardiq/war-room/${encodeURIComponent(companyUuid)}`;
  return programmeId ? `${base}?programme=${encodeURIComponent(programmeId)}` : base;
}
