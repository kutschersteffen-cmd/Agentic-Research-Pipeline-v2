import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { List } from "./engagementList";
import { storing } from "../../../lib/storing";

export type Scope = "list" | "held";
export const DESK = ["stewardiq", "desk"] as const;
const listKey = (year: number, scope: Scope) => [...DESK, "list", year, scope];
const at = (year: number) => ({ params: { path: { year } } });
const company = (year: number, company_uuid: string) => ({ params: { path: { year, company_uuid } } });

export const useListYears = () =>
  useQuery({ queryKey: [...DESK, "years"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/lists")).years });

export const useEngagementList = (year: number, scope: Scope = "list", enabled = true) =>
  useQuery({
    queryKey: listKey(year, scope), enabled,
    queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/lists/{year}", { params: { path: { year }, query: { scope } } })),
  });

export type Change =
  | { kind: "add"; body: Omit<S["AddCompany"], "version"> }
  | { kind: "themes"; company: string; body: Omit<S["EditCompany"], "version"> }
  | { kind: "remove" | "not-engaged"; company: string; reason: string }
  | { kind: "load"; body: S["LoadList"] };

async function send(year: number, version: number, change: Change): Promise<List> {
  if (change.kind === "add") return unwrap(await typedApi.POST("/api/engagement/desk/lists/{year}/companies", { ...at(year), body: { ...change.body, version } }));
  if (change.kind === "load") return unwrap(await typedApi.POST("/api/engagement/desk/lists/{year}/load", { ...at(year), body: change.body }));
  const to = company(year, change.company);
  if (change.kind === "themes") return unwrap(await typedApi.PUT("/api/engagement/desk/lists/{year}/companies/{company_uuid}", { ...to, body: { ...change.body, version } }));
  const body = { reason: change.reason, version };
  if (change.kind === "remove") return unwrap(await typedApi.POST("/api/engagement/desk/lists/{year}/companies/{company_uuid}/remove", { ...to, body }));
  return unwrap(await typedApi.PUT("/api/engagement/desk/lists/{year}/companies/{company_uuid}/not-engaged", { ...to, body }));
}

/** Everything that shows engagements asks again, except what the call just brought. */
export const refreshOthers = (cache: QueryClient, answered?: readonly unknown[]) =>
  cache.invalidateQueries({ queryKey: ["stewardiq"], predicate: (q) => q.queryKey.join() !== answered?.join() });

/** Stores a change of the list with the version the page shows. The answer is the new list; everything else that reads it asks again. */
export function useListChange(year: number) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (change: Change) => storing(() => send(year, cache.getQueryData<List>(listKey(year, "list"))?.version ?? 0, change)),
    onSuccess: (list) => {
      cache.setQueryData(listKey(year, "list"), list);
      void refreshOthers(cache, listKey(year, "list"));
    },
    // Someone else may have changed the list: show what is stored now, so that the next try starts from it.
    onError: () => void cache.invalidateQueries({ queryKey: [...DESK, "list", year] }),
  });
}

export async function checkFile(year: number, file: File): Promise<S["ListCheck"]> {
  const form = new FormData();
  form.append("file", file);
  return unwrap(await typedApi.POST("/api/engagement/desk/lists/{year}/check", { ...at(year), body: { file: "" }, bodySerializer: () => form }));
}

export const downloadList = (year: number, query: string) => downloadFile(`${API_BASE}/api/engagement/desk/lists/${year}/file?${query}`, `engagement-list-${year}.xlsx`);
