import { API_BASE } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { Cube } from "./cube";
import { queryOf, type Filters } from "./filters";
import { toSaved, type Page, type Widget } from "./layouts";
import { storing, readFirst } from "../../../lib/storing";

const VOTES = "/api/stewardship/voting/votes";
const LAYOUTS = `${VOTES}/dashboards` as const;

export type FundGroup = S["FundGroup"];
export type Line = S["VoteLine"];
export type LineSort = "date" | "company" | "item" | "category" | "vote";
export type LineQuery = { limit?: number; offset?: number; sort?: LineSort; desc?: boolean };

export const votingKeys = {
  cube: ["stewardiq", "votes", "cube"] as const,
  guidelines: ["stewardiq", "votes", "guidelines"] as const,
  repeats: ["stewardiq", "votes", "repeats"] as const,
  lines: (filters: Filters, page: LineQuery) => ["stewardiq", "votes", "lines", filters, page] as const,
  stats: (group: "sector" | "country", year: number) => ["stewardiq", "votes", "stats", group, year] as const,
  fundGroups: ["stewardiq", "vote-fund-groups"] as const,
  layouts: ["stewardiq", "vote-dashboards"] as const,
  layout: (id: string) => ["stewardiq", "vote-dashboards", id] as const,
};

export const votingApi = {
  cube: () => typedApi.GET(`${VOTES}/cube`).then((r) => unwrap(r) as unknown as Cube), // the client widens the tuples to arrays
  guidelines: () => typedApi.GET(`${VOTES}/guidelines`).then((r) => unwrap(r)),
  repeats: () => typedApi.GET(`${VOTES}/repeats`).then((r) => unwrap(r)),
  lines: (filters: Filters, page: LineQuery) => typedApi.GET(VOTES, { params: { query: { ...queryOf(filters), ...page } as never } }).then((r) => unwrap(r)),
  /** The votes of one year in every group. */
  stats: (group: "sector" | "country", year: number) => typedApi.GET(`${VOTES}/stats`, { params: { query: { group_by: group, year: [year], limit: 200 } } }).then((r) => unwrap(r)),
  funds: () => typedApi.GET(`${VOTES}/funds`).then((r) => unwrap(r)),
  fundGroups: () => typedApi.GET(`${VOTES}/fund-groups`).then((r) => unwrap(r)),
  /** Adds a group, or replaces the one of this name; the server stores all groups at once. */
  saveFundGroup: async (group: FundGroup) => {
    const others = (await readFirst(votingApi.fundGroups)).filter((g) => g.name !== group.name);
    return storing(() => typedApi.PUT(`${VOTES}/fund-groups`, { body: [...others, group] }).then((r) => unwrap(r)));
  },
  layouts: () => typedApi.GET(LAYOUTS).then((r) => unwrap(r)),
  layout: (id: string) => typedApi.GET(`${LAYOUTS}/{dashboard_id}`, { params: { path: { dashboard_id: id } } }).then((r) => unwrap(r)),
  saveLayout: (id: string, page: Page, title: string, widgets: Widget[]) =>
    storing(() => typedApi.PUT(`${LAYOUTS}/{dashboard_id}`, { params: { path: { dashboard_id: id } }, body: { page, title, widgets: widgets.map(toSaved) } as S["DashboardIn"] }).then((r) => unwrap(r))),
  removeLayout: (id: string) => storing(() => typedApi.DELETE(`${LAYOUTS}/{dashboard_id}`, { params: { path: { dashboard_id: id } } }).then((r) => unwrap(r))),
  /** The address of a file with the vote lines of the filters. */
  fileUrl: (path: "export" | "report", format: "csv" | "xlsx", filters: Filters) => {
    const query = new URLSearchParams({ format });
    for (const [key, value] of Object.entries(queryOf(filters))) for (const v of [value ?? []].flat()) query.append(key, String(v));
    return `${API_BASE}${VOTES}/${path}?${query}`;
  },
};
