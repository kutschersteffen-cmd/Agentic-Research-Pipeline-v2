import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { components } from "../../../api/schema.gen";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { ArgusProfileOverrides, ArgusProfileSettings } from "../../../types";
import type { ThemeRef } from "../../theme-builder/address";

export type ThemeProfile = components["schemas"]["ExtractionProfileView"];

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
export const profileKey = (t: ThemeRef) => ["theme-builder", "extraction-profile", t.taxonomyId, t.version];

/** The profile the values of a theme are read with, and what differs from it. */
export const useThemeProfile = (t: ThemeRef) =>
  useQuery({ queryKey: profileKey(t), queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/extraction-profile", { params: at(t) })) });

/** The profiles of Argus, which a theme chooses from. */
export const useArgusProfiles = () => useQuery({ queryKey: ["argus", "profiles"], queryFn: () => api.listArgusProfiles() });

/** What each quality sets, so that choosing one moves the numbers that go with it, as in Argus. */
export const useModes = () => useQuery({ queryKey: ["argus", "modes"], queryFn: async () => (await api.getExtractionPipeline("custom")).modes });

/** The choice of a profile and of what differs from it, saved at once. One at a time, in the order they were made. */
export function useChooseProfile(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    scope: { id: `extraction-profile-${t.taxonomyId}-${t.version}` },
    mutationFn: async (choice: { profile: string; overrides: ArgusProfileOverrides }) =>
      unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/extraction-profile", { params: at(t), body: choice as never })),
    onSuccess: (view) => {
      qc.setQueryData(profileKey(t), view);
      void qc.invalidateQueries({ queryKey: ["theme-builder"], predicate: (q) => q.queryKey[1] !== "extraction-profile" });
    },
  });
}

const MODE_NAMES: Record<string, string> = { cheap: "Cheap", normal: "Normal", max: "Maximum" };

/** The one line under the schema: "Standard. Normal quality, up to 8 values per call, a person looks below 60 %." */
export function profileLine(p: Pick<ThemeProfile, "label" | "settings">): string {
  const s = p.settings as unknown as ArgusProfileSettings;
  const calls = s.batch_size > 1 ? `up to ${s.batch_size} values per call` : "one value per call";
  return `${p.label}. ${MODE_NAMES[s.mode] ?? s.mode} quality, ${calls}, a person looks below ${Math.round(s.send_below_score * 100)} %.`;
}
