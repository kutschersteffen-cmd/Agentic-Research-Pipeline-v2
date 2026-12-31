import { useQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../../../api/client";
import { typedApi, unwrap } from "../../../../../api/typedClient";
import type { S, Served } from "../../../../../types";
import { storing } from "../../../../../lib/storing";

export type Portfolio = Served<S["FollowedPortfolio"]>;
export type Impact = Served<S["ImpactResult"]>;
export type BondImpact = Impact["bonds"][number];
export type Measure = "ghg_avoided" | "re_capacity" | "re_generation" | "energy_savings";
export type BondState = BondImpact["state"];
export type Level = NonNullable<BondImpact["level"]>;
export type EnvironmentalGoal = NonNullable<BondImpact["main_goal"]>;
export type GoalFigure = NonNullable<Impact["goal_figures"]>[number];
export type GoalMeasure = GoalFigure["measure"];
export type StageLine = NonNullable<Impact["stages"]>[number];
export type Stage = StageLine["stage"];
export type Comparison = Served<S["ListComparison"]>;
export type BondChange = Comparison["bonds"][number];
export type BondDetail = Served<S["BondDetail"]>;
export type ReportedFigure = BondDetail["pools"][number]["figures"][number];
export type CheckState = BondDetail["checks"][number]["state"];
export type CheckKey = BondDetail["checks"][number]["key"];
export type TaxonomyProfile = NonNullable<BondDetail["pools"][number]["taxonomy"]>;
export type LastSearch = Served<S["LastSearch"]>;
export type Criterion = BondDetail["criteria"]["criteria"][number];
export type ToCheck = Served<S["ToCheck"]>;
export type FigureToCheck = ToCheck["figures"][number];
export type BondSum = Served<S["ImpactSums"]>["bonds"][number];
export type NewList = { portfolio: string; portfolioId?: string; date: string; volume: number; file: File };

const get = {
  portfolios: () => typedApi.GET("/api/argus/green-bonds/portfolios").then((r) => unwrap(r).portfolios as Portfolio[]),
  impact: (portfolio_id: string, as_of_date: string) => typedApi.GET("/api/argus/green-bonds/impact", { params: { query: { portfolio_id, as_of_date } } }).then((r) => unwrap(r) as Impact),
  sums: (portfolio_id: string, as_of_date: string) => typedApi.GET("/api/argus/green-bonds/impact/sums", { params: { query: { portfolio_id, as_of_date } } }).then((r) => unwrap(r) as Served<S["ImpactSums"]>),
  goals: (portfolio_id: string, as_of_date: string) => typedApi.GET("/api/argus/green-bonds/impact/goals", { params: { query: { portfolio_id, as_of_date } } }).then((r) => unwrap(r) as Served<S["Goals"]>),
  changes: (portfolio_id: string, before: string, after: string) =>
    typedApi.GET("/api/argus/green-bonds/changes", { params: { query: { portfolio_id, before, after } } }).then((r) => unwrap(r) as Comparison),
  bond: (security_id: string) => typedApi.GET("/api/argus/green-bonds/bonds/{security_id}", { params: { path: { security_id } } }).then((r) => unwrap(r) as BondDetail),
  checks: (portfolio_id: string, as_of_date: string) => typedApi.GET("/api/argus/green-bonds/impact/checks", { params: { query: { portfolio_id, as_of_date } } }).then((r) => unwrap(r) as Served<S["ChecksOfList"]>),
  finds: () => typedApi.GET("/api/argus/green-bonds/report-finds").then((r) => unwrap(r) as Served<S["Finds"]>),
  schedule: () => typedApi.GET("/api/argus/green-bonds/report-finds/schedule").then((r) => unwrap(r) as Served<S["SearchSchedule"]>),
  releaseState: (calculation_id: string) => typedApi.GET("/api/argus/green-bonds/calculations/{calculation_id}/release", { params: { path: { calculation_id } } }).then((r) => unwrap(r) as Served<S["ReleaseState"]>),
  toCheck: (portfolio_id: string, as_of_date: string) =>
    typedApi.GET("/api/argus/green-bonds/figures", { params: { query: { portfolio_id, as_of_date } } }).then((r) => unwrap(r) as ToCheck),
  saved: (portfolio_id: string) => typedApi.GET("/api/argus/green-bonds/calculations", { params: { query: { portfolio_id } } }).then((r) => unwrap(r).calculations as Served<S["SavedCalculation"]>[]),
  savedOne: (calculation_id: string) => typedApi.GET("/api/argus/green-bonds/calculations/{calculation_id}", { params: { path: { calculation_id } } }).then((r) => unwrap(r) as Served<S["CheckedCalculation"]>),
};

export const impactApi = {
  /** What a person saw on the page: nothing more to say, another number, or why the figure must not count. */
  check: (figure_id: number, seen: { value?: number; wrong?: string }) =>
    storing(() => typedApi.POST("/api/argus/green-bonds/figures/{figure_id}/check", { params: { path: { figure_id } }, body: seen }).then((r) => unwrap(r))),
  save: (portfolio_id: string, as_of_date: string) => typedApi.POST("/api/argus/green-bonds/calculations", { body: { portfolio_id, as_of_date } }).then((r) => unwrap(r)),
  confirmReport: (security_id: string, pool_id: string) =>
    storing(() => typedApi.POST("/api/argus/green-bonds/bonds/{security_id}/reports/{pool_id}/confirm", { params: { path: { security_id, pool_id } } }).then((r) => unwrap(r))),
  release: (calculation_id: string) => storing(() => typedApi.POST("/api/argus/green-bonds/calculations/{calculation_id}/release", { params: { path: { calculation_id } } }).then((r) => unwrap(r))),
  searchReports: () => typedApi.POST("/api/argus/green-bonds/report-finds/search").then((r) => unwrap(r)),
  saveSchedule: (enabled: boolean, interval_hours: number) => storing(() => typedApi.PUT("/api/argus/green-bonds/report-finds/schedule", { body: { enabled, interval_hours } }).then((r) => unwrap(r))),
  decideFind: (find_id: number, decision: "useful" | "dismissed") => storing(() => typedApi.POST("/api/argus/green-bonds/report-finds/{find_id}", { params: { path: { find_id } }, body: { decision } }).then((r) => unwrap(r))),
  addList: ({ portfolio, portfolioId, date, volume, file }: NewList) => {
    const form = new FormData();
    form.append("portfolio", portfolio);
    if (portfolioId) form.append("portfolio_id", portfolioId);
    form.append("as_of_date", date);
    form.append("volume_eur", String(volume));
    form.append("file", file);
    return typedApi.POST("/api/argus/green-bonds/lists", { body: { portfolio, as_of_date: date, volume_eur: volume, file: "" }, bodySerializer: () => form }).then((r) => unwrap(r));
  },
};

/** Files the server makes; `downloadFile` fetches them with the sign-in. */
export const fileUrl = {
  workbook: (portfolio: string, day: string) => `${API_BASE}/api/argus/green-bonds/impact/workbook?${new URLSearchParams({ portfolio_id: portfolio, as_of_date: day })}`,
  auditPackage: (calculationId: string) => `${API_BASE}/api/argus/green-bonds/calculations/${calculationId}/package`,
  investorReport: (calculationId: string) => `${API_BASE}/api/argus/green-bonds/calculations/${calculationId}/report`,
};

/** A stored report; `PdfPageView` asks for its pages under this address. */
export const reportUrl = (document: string) => `${API_BASE}/api/argus/green-bonds/reports/${encodeURIComponent(document)}`;

export const impactKey = ["argus", "green-bonds"] as const;
const own = (...key: string[]) => [...impactKey, ...key];

export const usePortfolios = (enabled: boolean) => useQuery({ queryKey: own("portfolios"), queryFn: get.portfolios, enabled });
export const useImpact = (portfolio: string, day: string) => useQuery({ queryKey: own("impact", portfolio, day), queryFn: () => get.impact(portfolio, day) });
export const useSums = (portfolio: string, day: string) => useQuery({ queryKey: own("sums", portfolio, day), queryFn: () => get.sums(portfolio, day) });
export const useGoals = (portfolio: string, day: string) => useQuery({ queryKey: own("goals", portfolio, day), queryFn: () => get.goals(portfolio, day) });
export const useChanges = (portfolio: string, before: string, after: string) =>
  useQuery({ queryKey: own("changes", portfolio, before, after), queryFn: () => get.changes(portfolio, before, after) });
export const useBond = (securityId: string) => useQuery({ queryKey: own("bond", securityId), queryFn: () => get.bond(securityId) });
export const useToCheck = (portfolio: string, day: string) => useQuery({ queryKey: own("to-check", portfolio, day), queryFn: () => get.toCheck(portfolio, day) });
export const useSaved = (portfolio: string) => useQuery({ queryKey: own("saved", portfolio), queryFn: () => get.saved(portfolio) });
export const useSavedOne = (id: string) => useQuery({ queryKey: own("saved-one", id), queryFn: () => get.savedOne(id) });
export const useChecks = (portfolio: string, day: string) => useQuery({ queryKey: own("checks", portfolio, day), queryFn: () => get.checks(portfolio, day) });
export const useFinds = () => useQuery({ queryKey: own("finds"), queryFn: get.finds, refetchInterval: (q) => (["queued", "running"].includes(q.state.data?.last_search?.state ?? "") ? 5000 : false) });
export const useSearchSchedule = () => useQuery({ queryKey: own("search-schedule"), queryFn: get.schedule });
export const useReleaseState = (id: string) => useQuery({ queryKey: own("release", id), queryFn: () => get.releaseState(id) });
