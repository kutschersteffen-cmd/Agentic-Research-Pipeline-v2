import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";

// The reads of the Portfolios workspace. Every key starts with "portfolios": a new holdings file makes all of them stale.
export const allPortfolioReads = { queryKey: ["portfolios"] as const };
/** Names and tags, for every signed-in user. */
export const portfoliosQuery = { queryKey: ["portfolios", "list"] as const, queryFn: () => api.listPortfolios() };
/** The figures of each portfolio, the largest volume first; 403 without holdings access. */
export const summaryQuery = { queryKey: ["portfolios", "summary"] as const, queryFn: () => typedApi.GET("/api/portfolio/summary").then((r) => unwrap(r)) };
export const holdersQuery = { queryKey: ["portfolios", "holders"] as const, queryFn: () => api.listHolders().then((r) => r.holders) };
export const monthlyRunQuery = (month: string) => ({
  queryKey: ["portfolios", "monthly-run", month] as const,
  queryFn: () => api.monthlyRunStatus(month),
  enabled: month !== "",
});

export const NO_HOLDINGS_ACCESS = "Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.";
export const lacksHoldingsAccess = (error: Error | null) => error?.message.startsWith("403") ?? false;
