import { useMutation, useQueries, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../../api/typedClient";
import type { S } from "../../../../types";
import { DESK } from "../api";
import { storing, afterwards } from "../../../../lib/storing";

export type Dashboard = S["FigureDashboard"];
export type StoredWidget = S["FigureWidget"];

const figuresKey = (year: number) => [...DESK, "figures", year];
/** The figures of several years: null until all are there. One query each, so a comparison asks only for the years that are new. */
export const useFigures = (years: number[]) =>
  useQueries({
    queries: years.map((year) => ({
      queryKey: figuresKey(year), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/figures/{year}", { params: { path: { year } } })),
    })),
    combine: together,
  });

/** Declared once, so that the answer keeps its identity until a year changes. */
function together(queries: UseQueryResult<S["EngagementFigures"]>[]) {
  const loaded = queries.flatMap((q) => q.data ?? []);
  return {
    figures: loaded.length === queries.length ? loaded : null, isPending: queries.some((q) => q.isPending),
    error: queries.find((q) => q.error)?.error ?? null, refetch: () => queries.forEach((q) => q.isError && void q.refetch()),
  };
}

export function useTargetChange(year: number) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (body: S["NewTargetPath"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/figures/{year}/target", { params: { path: { year } }, body }))),
    onSettled: (_, error) => afterwards(error, cache.invalidateQueries({ queryKey: figuresKey(year) })), // after a refusal too: someone else changed it
  });
}

export function useTargetsChange(year: number) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (body: S["NewTargets"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/figures/{year}/targets", { params: { path: { year } }, body }))),
    onSettled: (_, error) => afterwards(error, cache.invalidateQueries({ queryKey: figuresKey(year) })),
  });
}

const DASHBOARDS = [...DESK, "dashboards"];
export const useDashboards = () => useQuery({ queryKey: DASHBOARDS, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/dashboards")) });

export type DashboardChange = { kind: "save"; title: string; widgets: StoredWidget[]; /** The own dashboard that is replaced; without it a new one is made. */ of?: Dashboard } | { kind: "remove"; id: string };

async function send(change: DashboardChange): Promise<Dashboard | null> {
  if (change.kind === "remove") {
    unwrap(await typedApi.DELETE("/api/engagement/desk/dashboards/{dashboard_id}", { params: { path: { dashboard_id: change.id } } }));
    return null;
  }
  const { title, widgets, of } = change;
  if (!of) return unwrap(await typedApi.POST("/api/engagement/desk/dashboards", { body: { title, widgets } }));
  return unwrap(await typedApi.PUT("/api/engagement/desk/dashboards/{dashboard_id}", { params: { path: { dashboard_id: of.id } }, body: { title, widgets, version: of.version } }));
}

/** Saves or removes an own dashboard; the answer is the saved one. */
export function useDashboardChange() {
  const cache = useQueryClient();
  return useMutation({ mutationFn: (change: DashboardChange) => storing(() => send(change)), onSettled: (_, error) => afterwards(error, cache.invalidateQueries({ queryKey: DASHBOARDS })) });
}
