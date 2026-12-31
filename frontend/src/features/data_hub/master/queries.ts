import type { QueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S, Served } from "../../../types";
import { storing } from "../../../lib/storing";

export type Change = Served<S["DataChangeOut"]>;
export type Unmatched = Served<S["UnmatchedSecurity"]>;
export type TwinGroup = Served<S["TwinGroup"]>;
export type TwinEntry = Served<S["TwinEntry"]>;
export type MasterCompany = Served<S["MasterCompany"]>;
export type Identifier = Served<S["MasterIdentifier"]>;
export type Scheme = Identifier["scheme"];
export const SCHEMES: Scheme[] = ["ISIN", "LEI", "CIK", "TICKER"];
export const schemeName = (scheme: Scheme) => (scheme === "TICKER" ? "Ticker" : scheme);

const KEY = "security-master";
const PAGE = 100;
export interface MasterFilter { q: string; sector: string; country: string }
const given = ({ q, sector, country }: MasterFilter) => ({ q: q || undefined, sector: sector || undefined, country: country || undefined });

export const toMatchQuery = { queryKey: [KEY, "unmatched"], queryFn: () => typedApi.GET("/api/data-hub/master/unmatched").then((r) => unwrap(r) as Served<S["ToMatch"]>) };
export const twiceQuery = { queryKey: [KEY, "twice"], queryFn: () => typedApi.GET("/api/data-hub/master/twice").then((r) => unwrap(r) as Served<S["ListedTwice"]>) };
export const companiesQuery = (filter: MasterFilter) => ({
  queryKey: [KEY, "companies", filter],
  queryFn: ({ pageParam }: { pageParam: number }) =>
    typedApi.GET("/api/data-hub/master/companies", { params: { query: { ...given(filter), offset: pageParam, limit: PAGE } } }).then((r) => unwrap(r) as Served<S["MasterPage"]>),
  initialPageParam: 0,
  getNextPageParam: (last: S["MasterPage"], pages: S["MasterPage"][]) => (pages.length * PAGE < last.total ? pages.length * PAGE : undefined),
});
export const companyQuery = (company_id: string) => ({
  queryKey: [KEY, "company", company_id],
  queryFn: () => typedApi.GET("/api/data-hub/master/companies/{company_id}", { params: { path: { company_id } } }).then((r) => unwrap(r) as MasterCompany),
});
export const companyChangesQuery = (company_id: string) => ({
  queryKey: [KEY, "company-changes", company_id],
  queryFn: () => typedApi.GET("/api/data-hub/master/companies/{company_id}/changes", { params: { path: { company_id } } }).then((r) => unwrap(r).changes as Change[]),
});
export const changesQuery = {
  queryKey: [KEY, "changes"],
  queryFn: ({ pageParam }: { pageParam: string | undefined }) =>
    typedApi.GET("/api/data-hub/changes", { params: { query: { before: pageParam, limit: PAGE } } }).then((r) => unwrap(r) as Change[]),
  initialPageParam: undefined as string | undefined,
  getNextPageParam: (last: Change[]) => (last.length === PAGE ? last[PAGE - 1].at : undefined),
};
/** What merging `drops` into `keep` moves, by group. */
export const mergePreviewQuery = (keep: string, drops: string[]) => ({
  queryKey: [KEY, "merge-preview", keep, drops],
  queryFn: async () => {
    const moved = new Map<string, number>();
    for (const drop of drops) {
      const { moves } = unwrap(await typedApi.GET("/api/data-hub/companies/merge-preview", { params: { query: { keep, drop } } }));
      for (const { what, rows } of moves) moved.set(what, (moved.get(what) ?? 0) + rows);
    }
    return [...moved];
  },
});

export const matchSecurity = (body: S["MatchIn"]) => storing(() => typedApi.POST("/api/data-hub/master/match", { body }).then((r) => unwrap(r) as Change));
export const setAside = (security_ids: string[]) => storing(() => typedApi.POST("/api/data-hub/master/set-aside", { body: { security_ids } }).then((r) => unwrap(r) as Change));
export const keepApart = (names: Record<string, string>) =>
  storing(() => typedApi.POST("/api/data-hub/master/keep-apart", { body: { company_ids: Object.keys(names), names } }).then((r) => unwrap(r) as Change));
export const followAdvice = () => storing(() => typedApi.POST("/api/data-hub/master/twice/follow").then((r) => unwrap(r)));
export const createCompany = (body: S["NewCompany"]) => storing(() => typedApi.POST("/api/data-hub/master/companies", { body }).then((r) => unwrap(r) as Change));
export const addIdentifier = (company_id: string, body: S["NewIdentifier"]) =>
  storing(() => typedApi.POST("/api/data-hub/master/companies/{company_id}/identifiers", { params: { path: { company_id } }, body }).then((r) => unwrap(r) as Change));
export const correctIdentifier = (company_id: string, identifier_id: number, body: S["IdentifierCorrection"]) =>
  storing(() => typedApi.POST("/api/data-hub/master/companies/{company_id}/identifiers/{identifier_id}/correct", { params: { path: { company_id, identifier_id } }, body }).then((r) => unwrap(r) as Change));
/** Each entry is a change of its own; `merged` hears of every one, also when a later one fails. */
export async function mergeInto(keep: string, drops: string[], merged: (change: Change) => void) {
  for (const drop of drops) merged(await storing(async () => unwrap(await typedApi.POST("/api/data-hub/companies/merge", { body: { keep, drop } }))) as Change);
}
export const undoChange = (change_id: string): Promise<Change> => storing(async () => {
  const answer = await typedApi.POST("/api/data-hub/changes/{change_id}/undo", { params: { path: { change_id } } });
  const detail = (answer.error as { detail?: { blocked_by?: { title: string }[] } } | undefined)?.detail;
  if (detail?.blocked_by) throw new Error(`Later changes are in the way. Undo them first: ${detail.blocked_by.map((b) => b.title).join("; ")}.`);
  return unwrap(answer) as Change;
});

/** Who is who counts on every page, so whatever is on screen is read again. */
export const readAgain = (queryClient: QueryClient) => queryClient.invalidateQueries();

/** An error of the API without its status number. */
export const reason = (error: Error) => error.message.replace(/^\d{3}: /, "");
/** A read that failed because the person may not see holdings. */
export const needsHoldings = (error: Error | null) => !!error && error.message.startsWith("403");
