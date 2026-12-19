import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";

export type FilterPayload = S["FilterPayload"];
export type FilterOptionsOut = S["FilterOptionsOut"];
export type FundOptionOut = S["FundOptionOut"];
export type FundGroupIn = S["FundGroupIn"];
export type FundGroupOut = S["FundGroupOut"];
export type OverviewOut = S["OverviewOut"];
export type WidgetColumnOut = S["WidgetColumnOut"];
export type WidgetPointOut = S["WidgetPointOut"];
export type WidgetQueryOut = S["WidgetQueryOut"];
export type ProposalRowOut = S["ProposalRowOut"];
export type ProposalsQueryOut = S["ProposalsQueryOut"];
export type WidgetSpec = S["WidgetSpec"];
export type DashboardIn = S["DashboardIn"];
export type DashboardOut = S["DashboardOut"];
export type CompanyTimelineEventOut = S["CompanyTimelineEventOut"];
export type CompanyTimelineOut = S["CompanyTimelineOut"];
export type RegionalBenchmarkOut = S["RegionalBenchmarkOut"];
export type CompanyPeerRowOut = S["CompanyPeerRowOut"];
export type CompanyPeerBenchmarkOut = S["CompanyPeerBenchmarkOut"];
export type RepeatOffenderItemOut = S["RepeatOffenderItemOut"];
export type RepeatOffendersOut = S["RepeatOffendersOut"];
export type SplitVoteItemOut = S["SplitVoteItemOut"];
export type SplitVotesOut = S["SplitVotesOut"];
export type ExportFormat = "xlsx" | "pptx" | "docx" | "pdf";

export const analyticsKeys = {
  filters: ["stewardiq", "vds", "filters"] as const,
  dashboards: ["stewardiq", "vds", "dashboards"] as const,
  fundGroups: ["stewardiq", "vds", "fund-groups"] as const,
  overview: (f: FilterPayload) => ["stewardiq", "vds", "overview", f] as const,
  companyTimeline: (f: FilterPayload) => ["stewardiq", "vds", "company-timeline", f] as const,
  regionalBenchmark: (focus: string, benchmark: string, sector: string | null, f: FilterPayload) =>
    ["stewardiq", "vds", "regional-benchmark", focus, benchmark, sector, f] as const,
  companyPeers: (company: string | null, sector: string | null, region: string | null, f: FilterPayload) =>
    ["stewardiq", "vds", "company-peers", company, sector, region, f] as const,
  repeatOffenders: (f: FilterPayload) => ["stewardiq", "vds", "repeat-offenders", f] as const,
  splitVotes: (f: FilterPayload) => ["stewardiq", "vds", "split-votes", f] as const,
  widget: (w: WidgetSpec, f: FilterPayload) =>
    ["stewardiq", "vds", "widget", w.dimension, w.metric, w.metrics ?? [], w.limit, w.sort_dir, f] as const,
  proposals: (f: FilterPayload, offset: number) => ["stewardiq", "vds", "proposals", f, offset] as const,
};

export const analyticsApi = {
  filters: () =>
    typedApi.GET("/api/stewardship/voting/analytics/filters").then((r) => unwrap(r)),
  overview: (body: FilterPayload) =>
    typedApi.POST("/api/stewardship/voting/analytics/overview", { body }).then((r) => unwrap(r)),
  companyTimeline: (body: FilterPayload) =>
    typedApi.POST("/api/stewardship/voting/analytics/company-timeline", { body }).then((r) => unwrap(r)),
  regionalBenchmark: (focus: string, benchmark: string, sector: string | null, filters: FilterPayload) =>
    typedApi
      .POST("/api/stewardship/voting/analytics/regional-benchmark", {
        body: { focus, benchmark, sector, filters },
      })
      .then((r) => unwrap(r)),
  companyPeers: (company_name: string | null, sector: string | null, region: string | null, filters: FilterPayload) =>
    typedApi
      .POST("/api/stewardship/voting/analytics/company-peers", {
        body: { company_name, sector, region, min_votable: 5, limit: 10, filters },
      })
      .then((r) => unwrap(r)),
  repeatOffenders: (body: FilterPayload) =>
    typedApi.POST("/api/stewardship/voting/analytics/repeat-offenders", { body }).then((r) => unwrap(r)),
  splitVotes: (body: FilterPayload) =>
    typedApi.POST("/api/stewardship/voting/analytics/split-votes", { body }).then((r) => unwrap(r)),
  queryWidget: (widget: WidgetSpec, filters: FilterPayload) =>
    typedApi
      .POST("/api/stewardship/voting/analytics/query", {
        body: {
          dimension: widget.dimension,
          metric: widget.metric,
          metrics: widget.metrics?.length ? widget.metrics : [widget.metric],
          limit: widget.limit ?? 12,
          sort_dir: widget.sort_dir ?? "desc",
          filters,
        },
      })
      .then((r) => unwrap(r)),
  proposals: (filters: FilterPayload, limit = 50, offset = 0) =>
    typedApi
      .POST("/api/stewardship/voting/analytics/proposals", { body: { filters, limit, offset } })
      .then((r) => unwrap(r)),
  dashboards: () =>
    typedApi.GET("/api/stewardship/voting/analytics/dashboards").then((r) => unwrap(r)),
  saveDashboard: (body: DashboardIn) =>
    typedApi.POST("/api/stewardship/voting/analytics/dashboards", { body }).then((r) => unwrap(r)),
  duplicateDashboard: (dashboard_id: string, name?: string) =>
    typedApi
      .POST("/api/stewardship/voting/analytics/dashboards/{dashboard_id}/duplicate", {
        params: { path: { dashboard_id } },
        body: { name: name ?? null },
      })
      .then((r) => unwrap(r)),
  deleteDashboard: async (dashboard_id: string) => {
    const { response } = await typedApi.DELETE("/api/stewardship/voting/analytics/dashboards/{dashboard_id}", {
      params: { path: { dashboard_id } },
    });
    if (!response.ok) throw new Error(`${response.status}: could not delete dashboard`);
  },
  fundGroups: () =>
    typedApi.GET("/api/stewardship/voting/analytics/fund-groups").then((r) => unwrap(r)),
  saveFundGroup: (body: FundGroupIn) =>
    typedApi.POST("/api/stewardship/voting/analytics/fund-groups", { body }).then((r) => unwrap(r)),
  deleteFundGroup: async (group_id: string) => {
    const { response } = await typedApi.DELETE("/api/stewardship/voting/analytics/fund-groups/{group_id}", {
      params: { path: { group_id } },
    });
    if (!response.ok) throw new Error(`${response.status}: could not delete fund group`);
  },
  exportReport: async (dashboard: DashboardOut, filters: FilterPayload, format: ExportFormat): Promise<void> => {
    const { data, response } = await typedApi.POST("/api/stewardship/voting/analytics/export", {
      body: {
        dashboard_id: dashboard.dashboard_id,
        dashboard: {
          dashboard_id: dashboard.dashboard_id,
          name: dashboard.name,
          description: dashboard.description ?? "",
          default_filters: dashboard.default_filters ?? {},
          widgets: dashboard.widgets ?? [],
        },
        filters,
        format,
        proposal_limit: 500,
      },
      parseAs: "blob",
    });
    if (!response.ok || !(data instanceof Blob)) {
      throw new Error(`${response.status}: export failed`);
    }
    const slug = dashboard.name.replace(/[^a-zA-Z0-9_-]+/g, "_").slice(0, 48) || "voting_report";
    const url = URL.createObjectURL(data);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug}.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
