import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { components } from "../../../api/schema.gen";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { ArgusProfileOverrides, ArgusProfileSettings, StepSettings } from "../../../types";
import type { ThemeRef } from "../../theme-builder/address";
import { storing } from "../../../lib/storing";

export type ThemeProfile = components["schemas"]["ExtractionProfileView"];

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
export const profileKey = (t: ThemeRef) => ["theme-builder", "extraction-profile", t.taxonomyId, t.version];

/** The profile the values of a theme are read with, and what differs from it. */
export const useThemeProfile = (t: ThemeRef) =>
  useQuery({ queryKey: profileKey(t), queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/extraction-profile", { params: at(t) })) });

/** The profiles of Argus, which a theme chooses from. */
export const useArgusProfiles = () => useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles() });

const THEME_BATCH = 8; // as in extraction_profile.py: eight values share a call where a quality reads one at a time
const forThemes = (modes: Record<string, StepSettings>) => Object.fromEntries(Object.entries(modes).map(([name, m]) =>
  [name, m.extraction_group_size != null && m.extraction_group_size <= 1 ? { ...m, extraction_group_size: THEME_BATCH } : m]));

/** What each quality sets, so that choosing one moves the numbers that go with it, as in Argus, with the values per call of a theme. */
export const useModes = () => useQuery({ queryKey: ["argus", "modes"], queryFn: async () => (await api.getExtractionPipeline("custom")).modes, select: forThemes });

/** The choice of a profile and of what differs from it, saved at once. One at a time, in the order they were made. */
export function useChooseProfile(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    scope: { id: `extraction-profile-${t.taxonomyId}-${t.version}` },
    mutationFn: (choice: { profile: string; overrides: ArgusProfileOverrides }) =>
      storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/extraction-profile", { params: at(t), body: choice as never }))),
    onSuccess: (view) => {
      qc.setQueryData(profileKey(t), view);
      void qc.invalidateQueries({ queryKey: ["theme-builder"], predicate: (q) => q.queryKey[1] !== "extraction-profile" || q.queryKey[3] !== t.version });
    },
  });
}

const MODE_NAMES: Record<string, string> = { cheap: "Cheap", normal: "Normal", max: "Maximum" };

/** The one line under the schema: "Standard. Normal quality, up to 8 values per call, a person looks below 60 %." */
export function profileLine(p: Pick<ThemeProfile, "label" | "settings"> & Partial<Pick<ThemeProfile, "app">>): string {
  const s = p.settings as unknown as ArgusProfileSettings;
  const checked = (s.reading ?? p.app?.reading) === "checked"; // this reading has its own numbers (`value_calls` on the server)
  const together = !checked ? s.batch_size : (s.read_together ?? p.app?.read_together) === "single" ? 1 : (s.fields_per_call ?? p.app?.fields_per_call ?? 1);
  const calls = together > 1 ? `up to ${together} values per call` : "one value per call";
  return `${p.label}. ${MODE_NAMES[s.mode] ?? s.mode} quality, ${calls}, a person looks below ${Math.round(s.send_below_score * 100)} %.`;
}
