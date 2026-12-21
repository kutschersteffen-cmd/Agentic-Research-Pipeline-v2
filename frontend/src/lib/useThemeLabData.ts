import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import type {
  CascadeStepResult,
  ExposureRow,
  ScopeCompany,
  StandardizedDataRule,
} from "../components/theme_lab/themeLabModel";
import { applyOverrides, cascadeRule, latestCompletedRun, matchRows, unmatchedRows, type OverrideLogEntry } from "./themeLab";
import { errorDetail } from "./themeLayers";

type PreFlightSummary = components["schemas"]["PreFlightSummary"];

/** What Step 1 has set; the cascade and the pre-flight check run on it, so an edit shows without a save. */
export interface ScopeFilters {
  regionsExcluded: string[];
  sectorsExcluded: string[];
  mcapMin: string;
  mcapMax: string;
  dataRules: StandardizedDataRule[];
  scopeOverrides: Record<string, "in" | "out">;
  /** What the saved workspace holds; the server's pre-flight check runs on it, not on an unsaved edit. */
  saved: { version: number; regionsExcluded: string[]; sectorsExcluded: string[]; mcapMin: number | null; mcapMax: number | null } | null;
}

export interface ThemeScope {
  status: "no-universe" | "loading" | "error" | "ready";
  error: string | null;
  /** The issuers left after the pre-filters, in the order of the saved universe. */
  rows: ScopeCompany[];
  baseCount: number;
  steps: CascadeStepResult[];
  inScopeIds: Set<string>;
  excludedReasons: Record<string, string>;
  summary: PreFlightSummary | null;
  /** False while Step 1 has an unsaved edit: the pre-flight counts then belong to the saved filters, not to the rows. */
  preflightCurrent: boolean;
}

const num = (text: string): number | null => (text.trim() && Number.isFinite(Number(text)) ? Number(text) : null);
const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

function matchesSaved(f: ScopeFilters): boolean {
  const s = f.saved;
  return (
    s !== null &&
    sameSet(f.regionsExcluded, s.regionsExcluded) &&
    sameSet(f.sectorsExcluded, s.sectorsExcluded) &&
    num(f.mcapMin) === s.mcapMin &&
    num(f.mcapMax) === s.mcapMax
  );
}

/** Step 3: the theme's saved universe through `prefilter-cascade` and `preflight`, both run by the server. */
export function useThemeScope(taxonomyId: string | undefined, sourceId: string, f: ScopeFilters): ThemeScope {
  const companiesQ = useQuery({
    queryKey: ["rd-lab-universe-companies", sourceId],
    enabled: Boolean(sourceId),
    queryFn: async () =>
      unwrap(await typedApi.GET("/api/rd-lab/universe-sources/{source_id}/companies", { params: { path: { source_id: sourceId } } })),
  });
  const companies = companiesQ.data;
  const path = { taxonomy_id: taxonomyId ?? "" };
  const ready = Boolean(taxonomyId && companies);
  const cascadeQ = useQuery({
    queryKey: ["rd-lab-cascade", taxonomyId, sourceId, f.regionsExcluded, f.sectorsExcluded, f.mcapMin, f.mcapMax, f.dataRules],
    enabled: ready,
    queryFn: async () =>
      unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/prefilter-cascade", {
          params: { path },
          body: {
            companies: companies!,
            regions_excluded: f.regionsExcluded,
            sectors_excluded: f.sectorsExcluded,
            market_cap_min_usd_m: num(f.mcapMin),
            market_cap_max_usd_m: num(f.mcapMax),
            data_rules: f.dataRules.map(cascadeRule),
            has_graph: false,
            graph_dirty: false,
          },
        }),
      ),
  });
  const preflightQ = useQuery({
    queryKey: ["rd-lab-preflight", taxonomyId, sourceId, f.saved?.version, f.scopeOverrides],
    enabled: ready,
    queryFn: async () =>
      unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/preflight", {
          params: { path },
          body: {
            companies: companies!.map((c) => ({
              company_id: c.company_id,
              name: c.name,
              region: c.region,
              sector: c.sector,
              market_cap_usd_m: c.market_cap_usd_m,
              has_reusable_extraction: false,
              scope_override: f.scopeOverrides[c.company_id] ?? null,
            })),
            activity_count: 1,
            batch: false,
            cost_per_pair_usd: 0.04,
          },
        }),
      ),
  });

  const remaining = new Set(cascadeQ.data?.remaining_company_ids ?? []);
  const rows: ScopeCompany[] = (companies ?? [])
    .filter((c) => remaining.has(c.company_id))
    .map((c) => ({ id: c.company_id, name: c.name ?? c.company_id, region: c.region ?? "—", sector: c.sector ?? "—", mcapM: c.market_cap_usd_m ?? null }));
  const excludedReasons = Object.fromEntries(
    (preflightQ.data?.impacts ?? []).filter((i) => i.status === "excluded_pre_funnel").map((i) => [i.company_id, i.reason]),
  );
  const failed = [companiesQ, cascadeQ, preflightQ].find((q) => q.isError);
  const status = !sourceId ? "no-universe" : failed ? "error" : cascadeQ.data && preflightQ.data ? "ready" : "loading";
  return {
    status,
    error: failed ? errorDetail(failed.error) : null,
    rows,
    baseCount: companies?.length ?? 0,
    steps: (cascadeQ.data?.steps ?? []).map((s) => ({
      id: s.step_id, label: s.label, removed: s.removed_count, remaining: s.remaining_count,
      statusTag: s.status === "pending_step_2" ? "PENDING STEP 2" : undefined,
    })),
    inScopeIds: new Set(rows.filter((r) => f.scopeOverrides[r.id] !== "out").map((r) => r.id)),
    excludedReasons,
    summary: preflightQ.data ?? null,
    preflightCurrent: matchesSaved(f),
  };
}

export interface ThemeExposure {
  status: "loading" | "error" | "no-run" | "ready";
  error: string | null;
  /** The latest completed run; its review queue is the Review screen. */
  runId: string | null;
  /** The matches of the latest completed run; empty without one. */
  rows: ExposureRow[];
  failedCount: number;
}

/** Step 4 and Research step 4: the matches of the taxonomy's latest completed theme run. */
export function useThemeRuns() {
  return useQuery({
    queryKey: ["rd-lab-theme-runs"],
    queryFn: async () => ((await api.listRuns("theme")) as { runs: Parameters<typeof latestCompletedRun>[0] }).runs,
  });
}

export function useThemeExposure(taxonomyId: string | undefined): ThemeExposure {
  const runsQ = useThemeRuns();
  const run = taxonomyId && runsQ.data ? latestCompletedRun(runsQ.data, taxonomyId) : null;
  const resultsQ = useQuery({
    queryKey: ["rd-lab-theme-results", run?.run_id],
    enabled: Boolean(run),
    queryFn: async () => ((await api.getThemeResults(run!.run_id)) as { results: Parameters<typeof matchRows>[0] }).results,
  });
  const failed = [runsQ, resultsQ].find((q) => q.isError);
  const status = failed ? "error" : !runsQ.data || (run && !resultsQ.data) ? "loading" : run ? "ready" : "no-run";
  return {
    status,
    error: failed ? errorDetail(failed.error) : null,
    runId: run?.run_id ?? null,
    rows: resultsQ.data ? matchRows(resultsQ.data) : [],
    failedCount: run?.failed_count ?? 0,
  };
}

/** What Step 4 and Research step 4 list: the run's matches, else the scoped issuers waiting for a run. */
export function exposureTableRows(exposure: ThemeExposure, scope: ThemeScope, overrideLog: OverrideLogEntry[]): ExposureRow[] {
  return exposure.status === "ready" ? applyOverrides(exposure.rows, overrideLog) : unmatchedRows(scope.rows);
}

type Bom = components["schemas"]["Bom"];
const NO_BOMS: Bom[] = [];

/** The bills of materials of one taxonomy version (shared with the graph page's cache entry). A theme without a graph answers 404: no BoM, not a failure. */
export function useThemeBoms(taxonomyId: string, version: number) {
  const query = useQuery({
    queryKey: ["theme-graph-boms", taxonomyId, version],
    enabled: Boolean(taxonomyId),
    queryFn: async () => {
      const res = await typedApi.GET("/api/boms/{taxonomy_id}/{version}", { params: { path: { taxonomy_id: taxonomyId, version } } });
      if (res.response?.status === 404) return [] as Bom[];
      return unwrap(res) as Bom[];
    },
    retry: false,
  });
  return { boms: Array.isArray(query.data) ? query.data : NO_BOMS, error: query.isError ? errorDetail(query.error) : null };
}
