import type { ExposureBucket, ExposureRow, ScopeCompany, StandardizedDataRule } from "../components/theme_lab/themeLabModel.ts";
import type { RadarFlag, RadarTheme, Taxonomy } from "../types.ts";

// Theme Lab's Themes and Candidates lists (spec research-workbench, slice 6).

/** The newest version of each taxonomy, in the order the API gave them. */
export function latestThemes(taxonomies: Taxonomy[]): Taxonomy[] {
  const newest = new Map<string, Taxonomy>();
  for (const t of taxonomies) {
    const have = newest.get(t.taxonomy_id);
    if (!have || t.version > have.version) newest.set(t.taxonomy_id, t);
  }
  return [...newest.values()];
}

const FLAG_RANK: Record<RadarFlag, number> = { accelerating: 0, rising: 1, new: 2, steady: 3, cooling: 4 };

/** The radar's themes with the flagged ones (accelerating, rising, new) first, each group by burst. */
export function flaggedFirst(themes: RadarTheme[]): RadarTheme[] {
  return [...themes].sort((a, b) => FLAG_RANK[a.flag] - FLAG_RANK[b.flag] || b.burst - a.burst);
}

/** The radar series that belongs to a theme: the one with the same name. */
export const signalOf = (name: string, themes: RadarTheme[]): RadarTheme | undefined =>
  themes.find((t) => t.label.trim().toLowerCase() === name.trim().toLowerCase());

// Real data for Theme Lab Step 3, Step 4 and Research step 4 (spec theme-lab-real-data, slice 1).

type RunManifest = { run_id: string; status: string; created_at: string; failed_count: number; params?: { taxonomy_id?: string } };
type CompanyMatch = {
  company_id: string;
  ticker?: string | null;
  name: string;
  activity_id: string;
  exposure_estimate: string;
  confidence: number;
  adjudicator_rationale?: string;
  decided_at?: string | null;
  revenue_exposure?: { revenue?: { value_pct?: number | null } } | null;
};

const BUCKET_OF_ESTIMATE: Record<string, ExposureBucket> = { pure_play: "High", significant: "Medium", minor: "Low", none: "None" };

/** The taxonomy's newest completed theme run (highest `created_at`), if it has one. */
export function latestCompletedRun(runs: RunManifest[], taxonomyId: string): RunManifest | null {
  const done = runs.filter((r) => r.status === "completed" && r.params?.taxonomy_id === taxonomyId);
  return done.reduce<RunManifest | null>((best, r) => (best === null || r.created_at > best.created_at ? r : best), null);
}

/** The taxonomy's newest theme run, whatever its status. */
export function latestRun(runs: RunManifest[], taxonomyId: string): RunManifest | null {
  return runs
    .filter((r) => r.params?.taxonomy_id === taxonomyId)
    .reduce<RunManifest | null>((best, r) => (best === null || r.created_at > best.created_at ? r : best), null);
}

/** One row per match, in the order of the run's results. A share the run did not disclose reads `Not Disclosed`, never 0%. */
export function matchRows(matches: CompanyMatch[]): ExposureRow[] {
  return matches.map((m) => {
    const share = m.revenue_exposure?.revenue?.value_pct;
    return {
      key: `${m.company_id}:${m.activity_id}`,
      id: m.company_id,
      name: m.name,
      ticker: m.ticker ?? m.company_id,
      matchedActivityIds: [m.activity_id],
      bucket: BUCKET_OF_ESTIMATE[m.exposure_estimate] ?? "None",
      revenueLabel: share == null ? "Not Disclosed" : `${Math.round(share * 100)}%`,
      confidenceLabel: m.confidence.toFixed(2),
      rationale: m.adjudicator_rationale ?? "",
      decidedAt: m.decided_at ?? undefined,
    };
  });
}

/** Before any run has matched them, the scoped issuers: `Not Yet Run` in every revenue-share cell. */
export function unmatchedRows(companies: ScopeCompany[]): ExposureRow[] {
  return companies.map((c) => ({
    key: c.id, id: c.id, name: c.name, ticker: c.id, matchedActivityIds: [], bucket: null,
    revenueLabel: "Not Yet Run", confidenceLabel: "—", rationale: "",
  }));
}

/** The Theme Lab data-rule operators as the backend's `DataRule.operator`. */
const RULE_OPERATOR = { ">=": "gte", "<=": "lte", ">": "gt", "<": "lt", "=": "eq" } as const;

/** A Step 1 data rule in the shape `prefilter-cascade` takes. */
export function cascadeRule(rule: StandardizedDataRule) {
  return {
    rule_id: rule.id,
    label: rule.label ?? `${rule.field} ${rule.op} ${rule.value}`,
    field: rule.field,
    operator: RULE_OPERATOR[rule.op],
    value: rule.value,
    keep_missing: rule.missingPolicy === "keep",
    enabled: rule.enabled,
    coverage_mode: rule.coverageMode ?? ("rev_capex_100" as const),
  };
}

const OPERATOR_OP: Record<string, StandardizedDataRule["op"]> = { gte: ">=", lte: "<=", gt: ">", lt: "<", eq: "=" };
const COVERAGE_MODES = ["rev_capex_100", "rev_100", "rev_capex_95"];
const GRANULAR_OPERATOR = "granular_graph_screen";

/** The comparison of a stored rule: the backend `operator` (`gte`), else the `op` (`>=`) an older Theme Lab wrote. */
function storedOp(raw: Record<string, unknown>): StandardizedDataRule["op"] | undefined {
  if (typeof raw.operator === "string") return OPERATOR_OP[raw.operator];
  const symbols: string[] = Object.values(OPERATOR_OP);
  return typeof raw.op === "string" && symbols.includes(raw.op) ? (raw.op as StandardizedDataRule["op"]) : undefined;
}

/** A workspace's stored `data_rules` split by what Step 1 can show. Rules written by the Setup stepper have the backend `DataRule` shape; ones
 * an older Theme Lab saved have `{id, op, missingPolicy}`, which `cascadeRule` turns into the first on the next save. `granular` is the
 * Granular Activity vs. ThemeGraph rule, `other` the rules Step 1 cannot edit (operators like `in`), which a save writes back unchanged. */
export function readStoredDataRules(stored: unknown): {
  rules: StandardizedDataRule[];
  granular: Record<string, unknown> | null;
  other: Record<string, unknown>[];
} {
  const out = { rules: [] as StandardizedDataRule[], granular: null as Record<string, unknown> | null, other: [] as Record<string, unknown>[] };
  for (const item of Array.isArray(stored) ? stored : []) {
    if (!item || typeof item !== "object") continue;
    const raw = item as Record<string, unknown>;
    if (raw.operator === GRANULAR_OPERATOR) {
      out.granular = raw;
      continue;
    }
    const op = storedOp(raw);
    const value = typeof raw.value === "number" || (typeof raw.value === "string" && raw.value.trim() !== "") ? Number(raw.value) : NaN;
    const id = raw.rule_id ?? raw.id;
    if (!op || !Number.isFinite(value) || typeof raw.field !== "string" || typeof id !== "string") {
      out.other.push(raw);
      continue;
    }
    out.rules.push({
      id,
      field: raw.field,
      op,
      value,
      unit: typeof raw.unit === "string" ? raw.unit : "",
      enabled: raw.enabled !== false,
      missingPolicy: typeof raw.keep_missing === "boolean" ? (raw.keep_missing ? "keep" : "exclude") : raw.missingPolicy === "exclude" ? "exclude" : "keep",
      label: typeof raw.label === "string" ? raw.label : undefined,
      coverageMode: COVERAGE_MODES.includes(String(raw.coverage_mode)) ? (raw.coverage_mode as StandardizedDataRule["coverageMode"]) : undefined,
    });
  }
  return out;
}

/** What Save Draft stores for Step 1's data rules: the rules in the backend shape, the Granular rule where the workspace had one or it is switched off, and the rules Step 1 cannot edit. */
export function storedDataRules(
  rules: StandardizedDataRule[],
  granular: { raw: Record<string, unknown> | null; active: boolean },
  other: Record<string, unknown>[],
): Record<string, unknown>[] {
  const graphRule =
    granular.raw || !granular.active
      ? [{ rule_id: "r_granular_graph", label: "Granular Activity vs. ThemeGraph", field: "granular_activity", operator: GRANULAR_OPERATOR, value: null, keep_missing: true, coverage_mode: "rev_capex_100", ...granular.raw, enabled: granular.active }]
      : [];
  return [...graphRule, ...rules.map(cascadeRule), ...other];
}

/** A run result as the export and the StewardIQ cohort take it: what the run knows, the rest empty. A company no run matched is `not_yet_run`. */
export function handoffRow(r: ExposureRow) {
  return {
    company_id: r.id, name: r.name, isin: "", lei: "", exposure: r.bucket ?? "", role: "", provenance: "", quote: r.rationale,
    filing_url: "", mnpi: false, status: r.bucket ? ("verified" as const) : ("not_yet_run" as const),
  };
}

const TIER_RANK: Record<string, number> = { High: 3, Medium: 2, Low: 1 };

/** The rows for the hand-off: one per company at its highest tier, and none for a company the run ruled out (tier "None", a rejected match). */
export function handoffRows(rows: ExposureRow[]) {
  const best = new Map<string, ExposureRow>();
  for (const r of rows) {
    if (r.bucket === "None") continue;
    const held = best.get(r.id);
    if (!held || (TIER_RANK[r.bucket ?? ""] ?? 0) > (TIER_RANK[held.bucket ?? ""] ?? 0)) best.set(r.id, r);
  }
  return [...best.values()].map(handoffRow);
}

/** One entry of the workspace's `override_log`. */
export interface OverrideLogEntry {
  override_id?: string;
  company_id?: string;
  activity_id?: string;
  old_tier?: string;
  new_tier?: string;
  rationale?: string;
  actor?: string;
  at?: string;
}

const TIERS: readonly string[] = ["High", "Medium", "Low", "None"];

/** The rows with the latest audited override of each company and activity applied to their bucket, unless a reviewer decided the match later. */
export function applyOverrides(rows: ExposureRow[], log: OverrideLogEntry[]): ExposureRow[] {
  const latest = new Map<string, OverrideLogEntry>();
  for (const e of log) {
    if (e.company_id && e.activity_id && e.new_tier && TIERS.includes(e.new_tier)) latest.set(`${e.company_id}:${e.activity_id}`, e);
  }
  return rows.map((r) => {
    const entry = r.bucket ? latest.get(r.key) : undefined;
    if (!entry || (r.decidedAt && entry.at && Date.parse(entry.at) < Date.parse(r.decidedAt))) return r;
    return { ...r, bucket: entry.new_tier as ExposureBucket, overridden: true };
  });
}
