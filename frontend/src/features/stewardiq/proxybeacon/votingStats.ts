import { API_BASE } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";

export type Stats = S["Stats"];
export type StatsRow = S["StatsRow"];
export type ReportScope = { kind: "all" } | { kind: "legal_entity" | "fund" | "group"; value: string };
export type Group = "year" | "category" | "country" | "region" | "sector" | "company" | "source" | "proponent";
export type StatsExtra = { sort?: "items" | "against_pct"; limit?: number; name?: string; then_by?: Group; then_limit?: number };

/** What the screen filters by; every value is one text, as it is in the address. */
export type Filters = {
  year?: string;
  source?: string;
  q?: string;
  againstOnly?: boolean;
  company?: string;
  category?: string;
  region?: string;
  sector?: string;
};

/** Without a source the API leaves out the filed votes of the index fund; "All sources" asks for them. */
export const ALL_SOURCES = "all";

const one = (v: string | undefined) => (v ? [v] : undefined);

export function query(f: Filters) {
  return {
    year: f.year ? [Number(f.year)] : undefined,
    source: [f.source || ALL_SOURCES],
    company: one(f.company),
    category: one(f.category),
    region: one(f.region),
    sector: one(f.sector),
    q: f.q || undefined,
    against_only: f.againstOnly || undefined,
  };
}

export const GROUP_LABELS: Record<Group, string> = {
  year: "Year", category: "Category", country: "Country", region: "Region", sector: "Sector", company: "Company", source: "Source", proponent: "Proponent",
};

export const PAGE = 100;

function downloadUrl(path: "export" | "report", f: Filters, fixed: Record<string, string>) {
  const usp = new URLSearchParams(fixed);
  for (const [key, values] of Object.entries(query(f))) {
    if (Array.isArray(values)) for (const v of values) usp.append(key, String(v));
    else if (values !== undefined) usp.append(key, String(values));
  }
  return `${API_BASE}/api/stewardship/voting/votes/${path}?${usp}`;
}

export const votingStatsKeys = {
  funds: () => ["stewardiq", "vote-funds"] as const,
  fundGroups: () => ["stewardiq", "vote-fund-groups"] as const,
  stats: (group: Group, f: Filters, extra: object = {}) => ["stewardiq", "vote-stats", group, f, extra] as const,
  lines: (f: Filters, page: number) => ["stewardiq", "vote-lines", f, page] as const,
};

export const votingStatsApi = {
  stats: (group: Group, f: Filters, extra: StatsExtra = {}) =>
    typedApi
      .GET("/api/stewardship/voting/votes/stats", { params: { query: { group_by: group, ...query(f), ...extra } } })
      .then((r) => unwrap(r)),
  lines: (f: Filters, page: number) =>
    typedApi
      .GET("/api/stewardship/voting/votes", { params: { query: { ...query(f), limit: PAGE, offset: page * PAGE } } })
      .then((r) => unwrap(r)),
  funds: () => typedApi.GET("/api/stewardship/voting/votes/funds").then((r) => unwrap(r)),
  fundGroups: () => typedApi.GET("/api/stewardship/voting/votes/fund-groups").then((r) => unwrap(r)),
  /** The address of the download of the filtered vote lines. */
  exportUrl: (format: "csv" | "xlsx", f: Filters) => downloadUrl("export", f, { format }),
  /** The address of the Excel votes report of a scope, within the filters of the screen. */
  reportUrl: (f: Filters, scope: ReportScope) =>
    downloadUrl("report", f, { format: "xlsx", ...(scope.kind === "all" ? {} : { [scope.kind]: scope.value }) }),
};
