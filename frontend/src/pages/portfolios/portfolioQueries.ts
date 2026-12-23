import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";

// The reads of one portfolio's page (spec research-workbench, slice 4).
export const alertsQuery = { queryKey: ["portfolios", "alerts"] as const, queryFn: () => api.listAlerts() };
export const monitorQuery = (portfolioId: string) => ({
  queryKey: ["portfolios", "monitor", portfolioId] as const,
  queryFn: () => typedApi.GET("/api/portfolio/monitor", { params: { query: { portfolio_id: portfolioId, top_n: 200 } } }).then((r) => unwrap(r)),
});
