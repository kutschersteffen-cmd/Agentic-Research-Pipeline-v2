import { useQuery } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import type { components } from "../../../api/schema.gen";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { ThemeRef } from "../../theme-builder/address";
import { WAIT_MS } from "../../theme-builder/themeApi";
import { storing } from "../../../lib/storing";

type Schemas = components["schemas"];
export type ThemeValues = Schemas["ThemeValuesView"];
export type ValueRow = Schemas["ThemeValueRow"];
export type ValueField = Schemas["ThemeValueField"];
export type ClearValues = Schemas["ClearValuesGroup"];

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
const atValue = (t: ThemeRef, companyId: string, fieldId: string) => ({ path: { ...at(t).path, company_id: companyId, field_id: fieldId } });
const BASE = "/api/theme-builder/themes/{taxonomy_id}/{version}/values";

/** The values read for the theme with what a person decided; it asks again now and then while the values are read. How far the reading
 * is, and its end, comes from `useRunView`: all rows of a long list are megabytes, too much for every 3 seconds. */
export const useValues = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "values", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET(BASE, { params: at(t) })),
    refetchInterval: (q) => (q.state.data?.state === "running" || q.state.data?.state === "stopping" ? WAIT_MS : false),
  });

export type ValueVerdict = { kind: "approve" | "reject"; note: string } | { kind: "correct"; value: string | number | boolean; note: string } | { kind: "undo" };

/** Records what a person decided on one value; `undo` takes the decision back. */
export const decideValue = async (t: ThemeRef, row: Pick<ValueRow, "company_id" | "field_id">, verdict: ValueVerdict) => {
  const body = verdict.kind === "undo" ? { decision: null }
    : verdict.kind === "correct" ? { decision: "correct" as const, value: verdict.value, note: verdict.note || null }
      : { decision: verdict.kind, note: verdict.note || null };
  return storing(async () => unwrap(await typedApi.PUT(`${BASE}/{company_id}/{field_id}`, { params: atValue(t, row.company_id, row.field_id), body })));
};

/** Reads the values that are missing, with a limit in USD or none; `again` reads all of them again with the profile of now. */
export const startValues = async (t: ThemeRef, costLimitUsd: number | null, again = false) =>
  unwrap(await typedApi.POST(`${BASE}/run`, { params: at(t), body: again ? { cost_limit_usd: costLimitUsd, again } : { cost_limit_usd: costLimitUsd } }));
export const stopValues = (t: ThemeRef) => storing(async () => unwrap(await typedApi.POST(`${BASE}/stop`, { params: at(t) })));
export const continueValues = async (t: ThemeRef, costLimitUsd?: number | null) =>
  unwrap(await typedApi.POST(`${BASE}/continue`, { params: at(t), body: costLimitUsd === undefined ? {} : { cost_limit_usd: costLimitUsd } }));

/** Approves these clear values, or takes the approval back. */
export const setClearValues = (t: ThemeRef, values: [string, string][], approved: boolean) =>
  storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/clear", { params: at(t), body: { values, approved } })));

export type Classification = Schemas["ClassificationView"];
export type ClassifiedCompany = Classification["companies"][number];

export const useClassification = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "classification", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/classification", { params: at(t) })),
    refetchInterval: (q) => (q.state.data?.state === "running" || q.state.data?.state === "stopping" ? WAIT_MS : false),
  });

export const setLimits = (t: ThemeRef, limits: { pure_play: number; growing: number }) =>
  storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/classification/limits", { params: at(t), body: limits })));

export const downloadValues = (t: ThemeRef) =>
  downloadFile(`${API_BASE}/api/theme-builder/themes/${encodeURIComponent(t.taxonomyId)}/${t.version}/values.csv`, "values.csv");
