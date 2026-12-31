import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { ArgusProfileSettings, S } from "../types";

export type AppSettings = Partial<S["AppSettings"]>;

/** What a run uses for the keys its settings leave empty: the app's own values under the chosen mode. */
export function useAppSettings(now: Pick<ArgusProfileSettings, "mode"> & Partial<ArgusProfileSettings> | null | undefined): AppSettings {
  const all = useQuery({ queryKey: ["argus", "app-settings"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/profiles/app-settings")), staleTime: 300_000 }).data;
  const stored: AppSettings = (now && all?.[now.mode]) || {};
  // unset, a second model checks unless the model reads what code checked
  const app = { ...stored, second_model: stored.second_model ?? (now?.reading ?? stored.reading) !== "checked" };
  return now?.search === "words" ? { ...app, reranker: "off" } : app; // a search by words only never reranks on its own
}
