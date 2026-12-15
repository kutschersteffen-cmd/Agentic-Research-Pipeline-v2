import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";

// The reads of the Portfolios pages (spec research-workbench, slice 4); the list pane and both pages share these keys.
export const portfoliosQuery = { queryKey: ["portfolios", "list"] as const, queryFn: () => api.listPortfolios() };
export const groupsQuery = { queryKey: ["portfolios", "groups"] as const, queryFn: () => typedApi.GET("/api/portfolio/groups").then((r) => unwrap(r)) };
export const alertsQuery = { queryKey: ["portfolios", "alerts"] as const, queryFn: () => api.listAlerts() };
export const monitorQuery = (portfolioId: string) => ({
  queryKey: ["portfolios", "monitor", portfolioId] as const,
  queryFn: () => typedApi.GET("/api/portfolio/monitor", { params: { query: { portfolio_id: portfolioId, top_n: 200 } } }).then((r) => unwrap(r)),
});
