import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { Alert, AlertRule, AlertStatus, DataPointSchema, S, Served } from "../../../types";
import { storing } from "../../../lib/storing";

// The reads of the Portfolios workspace. Every key starts with "portfolios": a new holdings file makes all of them stale.
export const allPortfolioReads = { queryKey: ["portfolios"] as const };
/** A name without the source and date at its end, `DAX (public ETF holdings, 2026-11-02)`: the date has a column of its own. */
export const plainName = (name: string): string => name.replace(/ \([^()]*\d{4}-\d{2}-\d{2}\)$/, "");
const named = <P extends { name: string }>(portfolios: P[]): P[] => portfolios.map((p) => ({ ...p, name: plainName(p.name) }));

/** Names and tags, for every signed-in user. */
export const portfoliosQuery = { queryKey: ["portfolios", "list"] as const, queryFn: () => api.listPortfolios().then(named) };
/** The figures of each portfolio, the largest volume first; 403 without holdings access. */
export const summaryQuery = { queryKey: ["portfolios", "summary"] as const, queryFn: () => typedApi.GET("/api/portfolio/summary").then((r) => named(unwrap(r))) };
/** Every held company of one portfolio, or of `all` together, with its facts. */
export const positionsQuery = (portfolioId: string) => ({
  queryKey: ["portfolios", "positions", portfolioId] as const,
  queryFn: () => typedApi.GET("/api/portfolio/positions", { params: { query: { portfolio_id: portfolioId } } }).then((r) => unwrap(r)),
});
/** Financed emissions, Scope 1 + 2, of the newest 12 months; for `all` one series per portfolio. */
export const emissionsHistoryQuery = (portfolioId: string) => ({
  queryKey: ["portfolios", "emissions-history", portfolioId] as const,
  queryFn: () => typedApi.GET("/api/portfolio/emissions-history", { params: { query: { portfolio_id: portfolioId } } }).then((r) => unwrap(r)),
});
const HOLDINGS_VIEWS = { kind: "holdings-views" } as const;
/** Saved sets of extra columns, shared by everybody. Not under "portfolios": a new holdings file changes none. */
export const holdingsViewsQuery = {
  queryKey: ["portfolio-holdings-views"] as const,
  queryFn: () => typedApi.GET("/api/portfolio/workspace/{kind}", { params: { path: HOLDINGS_VIEWS } }).then((r) => unwrap(r) as S["HoldingsView"][]),
};
export const saveHoldingsView = ({ id, ...body }: S["HoldingsView"]) =>
  storing(() => typedApi.PUT("/api/portfolio/workspace/{kind}/{document_id}", { params: { path: { ...HOLDINGS_VIEWS, document_id: id } }, body }).then((r) => unwrap(r)));
export const holdersQuery = { queryKey: ["portfolios", "holders"] as const, queryFn: () => api.listHolders().then((r) => r.holders) };
export const monthlyRunQuery = (month: string) => ({
  queryKey: ["portfolios", "monthly-run", month] as const,
  queryFn: () => api.monthlyRunStatus(month),
  enabled: month !== "",
});

/** Rules and alerts. Not under "portfolios": they change by themselves, a new holdings file only with the next check. */
const allAlertReads = ["portfolio-alerts"] as const;
export const alertReads = { queryKey: allAlertReads };
export const rulesQuery = { queryKey: [...allAlertReads, "rules"], queryFn: () => typedApi.GET("/api/portfolio/monitoring/rules").then((r) => unwrap(r) as AlertRule[]) };
export const alertsQuery = { queryKey: [...allAlertReads, "alerts"], queryFn: () => typedApi.GET("/api/portfolio/monitoring/alerts").then((r) => unwrap(r) as Alert[]) };
/** The names and units of the climate fields a rule can test. */
export const ruleFieldsQuery = { queryKey: ["climate-schema"], queryFn: () => typedApi.GET("/api/climate/schema").then((r) => (unwrap(r) as DataPointSchema).fields) };
/** Stores a rule: one with a known `rule_id` is replaced, any other is new. */
export const saveRule = (body: S["AlertRule"]) => storing(() => typedApi.POST("/api/portfolio/monitoring/rules", { body }).then((r) => unwrap(r)));
export const deleteRule = (rule_id: string) => storing(() => typedApi.DELETE("/api/portfolio/monitoring/rules/{rule_id}", { params: { path: { rule_id } } }).then((r) => unwrap(r)));
export const clearAlerts = (rule_id: string, body: S["ClearAlertsRequest"]) =>
  storing(() => typedApi.POST("/api/portfolio/monitoring/rules/{rule_id}/clear-alerts", { params: { path: { rule_id } }, body }).then((r) => unwrap(r)));
export const setAlertStatus = ({ scope_id, alert_id }: Alert, status: AlertStatus) =>
  storing(() => typedApi.POST("/api/portfolio/monitoring/alerts/{scope_id}/{alert_id}/transition", { params: { path: { scope_id, alert_id } }, body: { status, reason: "" } }).then((r) => unwrap(r)));
/** Checks every rule against the latest holdings now and answers how many alerts are new. */
export const checkRules = () =>
  typedApi.POST("/api/portfolio/monitoring/evaluate-now").then((r) => {
    const raised = unwrap(r) as { threshold_alerts_raised: number; news_alerts_raised: number };
    return raised.threshold_alerts_raised + raised.news_alerts_raised;
  });
/** How much of a portfolio is engaged, and what its companies lack in each engagement programme. */
export const engagementQuery = (portfolioId: string) => ({
  queryKey: ["portfolios", "engagement", portfolioId] as const,
  queryFn: () => typedApi.GET("/api/portfolio/monitor", { params: { query: { portfolio_id: portfolioId === "all" ? undefined : portfolioId } } }).then((r) => unwrap(r)),
});
export const askPortfolio = (question: string, portfolio_ids: string[]) => typedApi.POST("/api/portfolio/ask", { body: { question, portfolio_ids } }).then((r) => unwrap(r) as Served<S["AskAnswer"]>);

/** Changes the name or the labels of a portfolio; what is left out stays. */
export async function patchPortfolio(portfolioId: string, change: Partial<S["PortfolioPatch"]>) {
  const body = change as S["PortfolioPatch"]; // the generated type wants every field
  await storing(async () => unwrap(await typedApi.PATCH("/api/portfolio/portfolios/{portfolio_id}", { params: { path: { portfolio_id: portfolioId } }, body })));
}

export const NO_HOLDINGS_ACCESS = "Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.";
export const lacksHoldingsAccess = (error: Error | null) => error?.message.startsWith("403") ?? false;
