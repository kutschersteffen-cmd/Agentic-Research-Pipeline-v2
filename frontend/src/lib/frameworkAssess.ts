/** Assessing companies inside a framework (spec design-studio-part2, slices 8 and 9): API calls, types and the pure
 * helpers the Plan assessment page, the company screen and the framework switch share. */
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { API_BASE } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { S, Served } from "../types";
import { frameworksApi, PILLARS, type FrameworkSummary, type Scoring } from "./frameworks";

import { PROJECT as CLIMATE_PROJECT } from "./transitionWorkbench";

/** The Scorecard Builder, a tab of the Scoring screen that stays as it was (spec design-studio-part2, slice 11). */
export const SCORECARD_BUILDER_HREF = "#/transition/scorecard?tab=builder";

export type CompanyRow = Served<S["FrameworkCompanyRow"]>;
export type CompanyDetail = Served<S["FrameworkCompanyDetail"]>;
export type SavedAssessment = Served<S["FrameworkAssessment"]>;
export type HandoffResult = Served<S["FrameworkHandoffResult"]>;
export type RunSummary = Served<S["FrameworkAssessmentSummary"]>;
export type RunCompany = SavedAssessment["companies"][number];
export type RunOverride = RunCompany["overrides"][number];
export type ProgrammeResult = Served<S["FrameworkProgrammeResult"]>;
export type PillarRating = NonNullable<CompanyRow["pillars"]["any_pillar"]>;

export const CLIMATE_FRAMEWORK = "fw_climate_transition";
const RATING_WORD: Record<PillarRating, string> = { supports: "Supports", partly: "Partly", blocks: "Blocks" };
export const ratingWord = (r: PillarRating | null) => (r ? RATING_WORD[r] : "Not rated");

const id = (framework_id: string) => ({ params: { path: { framework_id } } });

export const assessApi = {
  companies: async (framework_id: string) => unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/companies", id(framework_id))) as Served<S["FrameworkCompanyList"]>,
  companyRefs: async (framework_id: string) => unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/company-refs", id(framework_id))).refs,
  company: async (framework_id: string, ref: string) =>
    unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/companies/{ref}", { params: { path: { framework_id, ref } } })) as CompanyDetail,
  /** `scores` (a what-if) replaces those components' scores for this company; nothing is stored. */
  tryScoring: async (framework_id: string, ref: string, scoring: Scoring, scores: Record<string, number> = {}) =>
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/companies/{ref}/try", { params: { path: { framework_id, ref } }, body: { scoring, ...(Object.keys(scores).length ? { scores } : {}) } })) as CompanyDetail,
  run: async (framework_id: string) => unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/assessments", id(framework_id))) as SavedAssessment,
  runs: async (framework_id: string) => unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/assessments", id(framework_id))).assessments as RunSummary[],
  saved: async (framework_id: string, assessment_id: string) =>
    unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}", { params: { path: { framework_id, assessment_id } } })) as SavedAssessment,
  /** An override answers with itself; the run, with the override applied, is read again. */
  propose: async (framework_id: string, assessment_id: string, body: { issuer_ref: string; grade: string; rationale: string; evidence_url?: string }) => {
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}/overrides", { params: { path: { framework_id, assessment_id } }, body }));
    return assessApi.saved(framework_id, assessment_id);
  },
  ratify: async (framework_id: string, assessment_id: string, override_id: string) => {
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}/overrides/{override_id}/ratify", { params: { path: { framework_id, assessment_id, override_id } } }));
    return assessApi.saved(framework_id, assessment_id);
  },
  programme: async (framework_id: string, assessment_id: string, issuer_refs: string[], programme_name: string) =>
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}/programme", { params: { path: { framework_id, assessment_id } }, body: { issuer_refs, programme_name } })) as ProgrammeResult,
  handoff: async (framework_id: string, assessment_id: string) =>
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/assessments/{assessment_id}/handoff", { params: { path: { framework_id, assessment_id } }, body: { issuer_refs: null } })) as HandoffResult,
  csvUrl: (framework_id: string, assessment_id: string) => `${API_BASE}/api/design-studio/frameworks/${framework_id}/assessments/${assessment_id}/export.csv`,
};

/** The frameworks the screens switch between: those with a live version, Climate transition first, then by name. */
export function liveFrameworks(all: FrameworkSummary[]): FrameworkSummary[] {
  return all
    .filter((f) => f.live_version != null)
    .sort((a, b) => Number(b.framework_id === CLIMATE_FRAMEWORK) - Number(a.framework_id === CLIMATE_FRAMEWORK) || a.name.localeCompare(b.name));
}

/** The chosen framework of a screen: `?fw=<id>` in the address, Climate transition when it is absent. */
export function useFrameworkChoice() {
  const { search } = useLocation();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["frameworks"], queryFn: frameworksApi.list });
  const chosen = new URLSearchParams(search).get("fw") || CLIMATE_FRAMEWORK;
  const select = (next: string) => {
    const params = new URLSearchParams(search);
    params.set("fw", next);
    navigate({ search: `?${params}` });
  };
  return { frameworks: liveFrameworks(q.data ?? []), chosen, select, pending: q.isPending };
}

/** The project that holds the chosen framework's barriers and inputs. Climate transition's is known without a request. */
export function useFrameworkProject() {
  const { search } = useLocation();
  const frameworkId = new URLSearchParams(search).get("fw") || CLIMATE_FRAMEWORK;
  const q = useQuery({ queryKey: ["frameworks"], queryFn: frameworksApi.list, enabled: frameworkId !== CLIMATE_FRAMEWORK });
  const projectId = frameworkId === CLIMATE_FRAMEWORK ? CLIMATE_PROJECT : q.data?.find((f) => f.framework_id === frameworkId)?.project_id;
  return { frameworkId, projectId, error: q.error as Error | null };
}

/** A company's ref on the plan screens: `isin_<ISIN>` when it has one, else its registry UUID (as `argus_values` builds refs). */
export const issuerRef = (uuid: string, isin?: string | null) => (isin ? `isin_${isin}` : uuid);

/** The company screen's address; Climate transition, the default, stays out of it. */
export const companyScreenHref = (ref: string, framework_id: string, tab?: string) => {
  const params = new URLSearchParams();
  if (tab) params.set("tab", tab);
  if (framework_id !== CLIMATE_FRAMEWORK) params.set("fw", framework_id);
  const query = params.toString();
  return `#/transition/company/${encodeURIComponent(ref)}${query ? `?${query}` : ""}`;
};

export const ROW_TABS: [key: string, label: string, test: (r: CompanyRow) => boolean][] = [
  ["all", "All", () => true],
  ["credible", "Credible and feasible", (r) => r.conclusion === "Credible and feasible"],
  ["blocked", "Blocked", (r) => r.feasibility_tier === "Low"],
  ["weak", "Weak plan", (r) => r.credibility_tier === "Basic"],
  ["unplaced", "Not placed", (r) => !isPlaced(r)],
];

export const isPlaced = (r: CompanyRow): r is CompanyRow & { credibility: number; feasibility: number } => r.credibility != null && r.feasibility != null;
export const oneDecimal = (n: number | null) => (n == null ? "—" : n.toFixed(1));
export const pillarLabel = (key: string) => PILLARS.find(([k]) => k === key)?.[1] ?? key;
