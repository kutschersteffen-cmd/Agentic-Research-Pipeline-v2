import { useMutation, useQueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { detailOf } from "../../../lib/board";
import type { S } from "../../../types";
import { storing, afterwards } from "../../../lib/storing";

// What the Release pages read and send (spec data-hub, slice 6). Every key starts with "data-hub".

export type HubState = S["HubState"];
export type PositionKind = S["ChangedPosition"]["kind"];
export type PositionFilter = { portfolio?: string; kind?: PositionKind; q?: string };

const WHILE_APPLYING_MS = 2000;
const at = (state_id: string) => ({ path: { state_id } });

/** The state in use, the new one, the one that waits, and what is open. Read again while a release runs. */
export const overviewQuery = {
  queryKey: ["data-hub", "state"] as const,
  queryFn: () => typedApi.GET("/api/data-hub/state").then((r) => unwrap(r)),
  refetchInterval: ({ state }: { state: { data?: S["HubOverview"] } }) => (state.data?.waiting?.status === "applying" ? WHILE_APPLYING_MS : (false as const)),
};
/** The released states: the one in use, then the earlier ones, newest first. */
export const statesQuery = { queryKey: ["data-hub", "states"] as const, queryFn: () => typedApi.GET("/api/data-hub/states").then((r) => unwrap(r).states) };
export const stateQuery = (id: string) => ({ queryKey: ["data-hub", "states", id] as const, queryFn: () => typedApi.GET("/api/data-hub/states/{state_id}", { params: at(id) }).then((r) => unwrap(r)) });
export const compareQuery = (id: string) => ({
  queryKey: ["data-hub", "states", id, "compare"] as const,
  queryFn: () => typedApi.GET("/api/data-hub/states/{state_id}/compare", { params: at(id) }).then((r) => unwrap(r)),
});
export const previewQuery = (id: string, portfolio: string) => ({
  queryKey: ["data-hub", "states", id, "preview", portfolio] as const,
  queryFn: () => typedApi.GET("/api/data-hub/states/{state_id}/preview/{portfolio}", { params: { path: { state_id: id, portfolio } } }).then((r) => unwrap(r)),
});
export const positionsPage = (id: string, filter: PositionFilter, offset: number) =>
  typedApi.GET("/api/data-hub/states/{state_id}/positions", { params: { ...at(id), query: { ...filter, offset } } }).then((r) => unwrap(r));
export function exportPositions(id: string, filter: PositionFilter) {
  const query = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
  return downloadFile(`${API_BASE}/api/data-hub/states/${encodeURIComponent(id)}/positions.csv?${query}`, "positions.csv");
}
/** The values in use that Argus projects handed over, of one company or of the companies a portfolio holds. */
export const releasedValuesQuery = (of: { company: string } | { portfolio: string }) => ({
  queryKey: ["data-hub", "released-values", of] as const,
  queryFn: () => typedApi.GET("/api/data-hub/datasets/values", { params: { query: of } }).then((r) => unwrap(r).values),
});

export const sendState = (id: string, body: S["SendState"]) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/send", { params: at(id), body }).then((r) => unwrap(r)));
export const takeBack = (id: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/take-back", { params: at(id) }).then((r) => unwrap(r)));
export const release = (id: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/release", { params: at(id) }).then((r) => unwrap(r)));
export const retry = (id: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/retry", { params: at(id) }).then((r) => unwrap(r)));
export const sendBack = (id: string, reason: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/send-back", { params: at(id), body: { reason } }).then((r) => unwrap(r)));
export const askToGoBack = (id: string, reason: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/go-back", { params: at(id), body: { reason } }).then((r) => unwrap(r)));
export const approveGoingBack = (id: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/go-back/approve", { params: at(id) }).then((r) => unwrap(r)));
export const refuseGoingBack = (id: string, reason: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/go-back/refuse", { params: at(id), body: { reason } }).then((r) => unwrap(r)));
export const withdrawGoingBack = (id: string) => storing(() => typedApi.POST("/api/data-hub/states/{state_id}/go-back/withdraw", { params: at(id) }).then((r) => unwrap(r)));

/** One step on a state. Everything on screen is read again afterwards, also when it was refused: a release changes the figures of
 * every workspace, and a refusal mostly means that someone else was faster. */
export function useStep<A = void>(run: (input: A) => Promise<unknown>, onDone?: () => void) {
  const cache = useQueryClient();
  return useMutation({ mutationFn: run, onSuccess: onDone, onSettled: (_, error) => afterwards(error, cache.invalidateQueries()) });
}

type InTheWay = { message: string; blocked_by: { title: string }[] };

/** The sentence of a refused request. A refusal because of later changes comes as an object that names them. */
export function refusalOf(error: unknown): string {
  const detail = detailOf(error);
  if (!detail.startsWith("{")) return detail;
  const { message, blocked_by } = JSON.parse(detail) as InTheWay;
  return [message, ...blocked_by.map((change) => change.title)].join(" ");
}

/** A row edited outside a change is in the way for good: there is nothing to undo first (spec decision 25). */
export const neverGoesBack = (refusal: string) => refusal.includes("Edited in ");
