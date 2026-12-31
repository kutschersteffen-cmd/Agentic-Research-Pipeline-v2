import { queryOptions } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S, Served } from "../../../types";
import { sent } from "../library/api";
import { storing } from "../../../lib/storing";

export type Overview = Served<S["HubOverview"]>;
export type Feed = S["HubFeed"];
export type FeedName = Feed["feed"];
export type FileFeed = "holdings" | "index" | "security_master" | "esg";
export type Load = S["HubLoad"];
export type LoadDetail = S["HubLoadDetail"];
export type Check = S["LoadCheck"];
export type Point = S["HubPoint"];
export type Accept = S["AcceptPoints"];
export type Jump = S["EsgJump"];

const LOADS_PER_PAGE = 50;

// What the Overview and the Feeds pages read and send (spec data-hub, slice 5); the state itself is read by `release/api.ts`.

export const loadQuery = (load_id: string) =>
  queryOptions({ queryKey: ["data-hub", "load", load_id], queryFn: async () => unwrap(await typedApi.GET("/api/data-hub/loads/{load_id}", { params: { path: { load_id } } })) });
export const companiesWithoutEsgQuery = queryOptions({
  queryKey: ["data-hub", "no-esg"], queryFn: async () => unwrap(await typedApi.GET("/api/data-hub/points/no_esg/companies")).companies,
});

/** One page of the history, newest first; the next one starts before the last row. */
export const loadsQuery = (feed?: FeedName) => ({
  queryKey: ["data-hub", "loads", feed ?? "all"],
  queryFn: async ({ pageParam }: { pageParam: string | undefined }) =>
    unwrap(await typedApi.GET("/api/data-hub/loads", { params: { query: { feed, limit: LOADS_PER_PAGE, before: pageParam } } })).loads,
  initialPageParam: undefined as string | undefined,
  getNextPageParam: (last: Load[]) => (last.length === LOADS_PER_PAGE ? last[last.length - 1].loaded_at : undefined),
});

/** A file with what a person said about it. */
export type Upload = { file: File; feed: FileFeed; source: string; asOf: string; columns: Record<string, string | null> | null };
export type LoadOptions = { replace: boolean; remember: boolean; keepHeld: boolean };

function form({ file, feed, source, asOf, columns }: Upload): FormData {
  const out = new FormData();
  out.append("file", file);
  out.append("feed", feed);
  if (source) out.append("source_id", source);
  if (asOf) out.append("as_of", asOf);
  if (columns) out.append("columns", JSON.stringify(columns));
  return out;
}

export const checkFile = async (upload: Upload): Promise<Check> => unwrap(await typedApi.POST("/api/data-hub/loads/check", sent(form(upload))));

export async function loadFile(upload: Upload, options: LoadOptions): Promise<Load[]> {
  const body = form(upload);
  body.append("replace", String(options.replace));
  body.append("remember", String(options.remember));
  body.append("keep_held", String(options.keepHeld));
  return unwrap(await typedApi.POST("/api/data-hub/loads", sent(body))).loads;
}

const load = (load_id: string) => ({ params: { path: { load_id } } });
export const undoLoad = (id: string) => storing(async () => unwrap(await typedApi.POST("/api/data-hub/loads/{load_id}/undo", load(id))));
export const decideJump = (id: string, jump: Jump, keep: boolean) =>
  storing(async () => unwrap(await typedApi.POST("/api/data-hub/loads/{load_id}/jumps", { ...load(id), body: { company_id: jump.company_id, field_id: jump.field_id, keep } })));

export const acceptPoint = (body: Accept) => storing(async () => unwrap(await typedApi.POST("/api/data-hub/points/accept", { body })));
export const reopenPoint = (point_id: string) => storing(async () => unwrap(await typedApi.POST("/api/data-hub/points/reopen", { body: { point_id } })));

/** Fetches last month's ESG file into the new state; a month that is there already is replaced only with `replace`. */
export const pullEsg = async (replace: boolean) => unwrap(await typedApi.POST("/api/data-hub/feeds/esg/pull", { params: { query: { replace } } }));
export const pullNews = async () => unwrap(await typedApi.POST("/api/feeds/news/pull"));
