import { queryOptions } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { ArgusFlow } from "../types";
import { storing } from "./storing";

const at = (flow_id: string) => ({ params: { path: { flow_id } } });

/** Saved studies and saved Extraction Profiles: saved from one extraction under a name, used in another. */
export const savedApi = {
  saveStudy: (id: string, name: string) => storing(() => typedApi.PATCH("/api/argus/flows/{flow_id}", { ...at(id), body: { name } }).then((r) => unwrap(r) as ArgusFlow)),
  useStudy: (id: string, study: string) => storing(() => typedApi.POST("/api/argus/flows/{flow_id}/use-study", { ...at(id), body: { flow_id: study } }).then((r) => unwrap(r) as ArgusFlow)),
  saveProfile: (id: string, name: string, replace: boolean) => storing(() => typedApi.POST("/api/argus/flows/{flow_id}/save-profile", { ...at(id), body: { name, replace } }).then((r) => unwrap(r))),
  useProfile: (id: string, name: string) => storing(() => typedApi.POST("/api/argus/flows/{flow_id}/use-profile", { ...at(id), body: { name } }).then((r) => unwrap(r) as ArgusFlow)),
};

export const savedProfilesQuery = queryOptions({
  queryKey: ["argus", "extraction-profiles"],
  queryFn: async () => unwrap(await typedApi.GET("/api/argus/extraction-profiles")),
  staleTime: 30_000,
});
