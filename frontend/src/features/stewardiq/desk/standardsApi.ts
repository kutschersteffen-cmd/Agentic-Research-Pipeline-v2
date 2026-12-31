import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../lib/useSend";
import { useMemo } from "react";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "./api";
import { THEMES, type ThemeId } from "./engagementList";
import { storing } from "../../../lib/storing";

const at = (expectation_id: string) => ({ params: { path: { expectation_id } } });
const settingsKey = [...DESK, "settings"];

export const useGuidelines = () => useQuery({ queryKey: [...DESK, "guidelines"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/guidelines")) });
export const useFacts = () => useQuery({ queryKey: [...DESK, "facts"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/facts")) });
export const useExpectationCompanies = (id: string) =>
  useQuery({ queryKey: [...DESK, "expectation", id], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/expectations/{expectation_id}/companies", at(id))) });
export const useThemes = () => useQuery({ queryKey: [...DESK, "themes"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/themes")) });
export const useDeskSettings = () => useQuery({ queryKey: settingsKey, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/settings")) });

/** Theme id -> its name today; the shipped names until the answer is there. */
export function useThemeNames(): Record<ThemeId, string> {
  const themes = useThemes().data?.themes;
  return useMemo(() => (themes ? { ...THEMES, ...Object.fromEntries(themes.map((t) => [t.id, t.name])) } : THEMES), [themes]);
}

export const tryRule = async (rule: S["FactRule"], sectors: string[]) => unwrap(await typedApi.POST("/api/engagement/desk/expectations/try", { body: { rule, sectors } }));

/** What a person changes under Standards. */
export const standards = {
  add: async (body: S["ExpectationIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/expectations", { body })),
  edit: async (id: string, body: S["EditExpectation"]) => unwrap(await typedApi.PUT("/api/engagement/desk/expectations/{expectation_id}", { ...at(id), body })),
  remove: (id: string, version: number) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/expectations/{expectation_id}/remove", { ...at(id), body: { version } }))),
  check: (id: string, body: S["CompanyCheckIn"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/expectations/{expectation_id}/checks", { ...at(id), body }))),
  theme: async (theme_id: ThemeId, body: S["EditTheme"]) => unwrap(await typedApi.PUT("/api/engagement/desk/themes/{theme_id}", { params: { path: { theme_id } }, body })),
  settings: (body: S["DeskSettings"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/settings", { body }))),
};

/** Runs one of `standards`. Afterwards everything on the desk asks again, before the page goes on. */
export function useStandardsChange() {
  const cache = useQueryClient();
  const refresh = () => refreshOthers(cache);
  return useSend({ mutationFn: (send: () => Promise<unknown>) => send(), onSuccess: refresh, onError: refresh });
}
