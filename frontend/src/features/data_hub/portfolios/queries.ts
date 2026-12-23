import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";

// The reads of the Portfolios workspace. Every key starts with "portfolios": a new holdings file makes all of them stale.
export const allPortfolioReads = { queryKey: ["portfolios"] as const };
/** Names and tags, for every signed-in user. */
export const portfoliosQuery = { queryKey: ["portfolios", "list"] as const, queryFn: () => api.listPortfolios() };
/** The figures of each portfolio, the largest volume first; 403 without holdings access. */
export const summaryQuery = { queryKey: ["portfolios", "summary"] as const, queryFn: () => typedApi.GET("/api/portfolio/summary").then((r) => unwrap(r)) };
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
  typedApi.PUT("/api/portfolio/workspace/{kind}/{document_id}", { params: { path: { ...HOLDINGS_VIEWS, document_id: id } }, body }).then((r) => unwrap(r));
export const holdersQuery = { queryKey: ["portfolios", "holders"] as const, queryFn: () => api.listHolders().then((r) => r.holders) };
export const monthlyRunQuery = (month: string) => ({
  queryKey: ["portfolios", "monthly-run", month] as const,
  queryFn: () => api.monthlyRunStatus(month),
  enabled: month !== "",
});

/** Changes the name or the labels of a portfolio; what is left out stays. */
export async function patchPortfolio(portfolioId: string, change: Partial<S["PortfolioPatch"]>) {
  const body = change as S["PortfolioPatch"]; // the generated type wants every field
  unwrap(await typedApi.PATCH("/api/portfolio/portfolios/{portfolio_id}", { params: { path: { portfolio_id: portfolioId } }, body }));
}

export const NO_HOLDINGS_ACCESS = "Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.";
export const lacksHoldingsAccess = (error: Error | null) => error?.message.startsWith("403") ?? false;
