import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { DataPointSchema, S, Served } from "../../../types";

// What the Schema Workbench reads and writes on the server.

const at = (schema_id: string) => ({ params: { path: { schema_id } } });

/** The latest version of a schema. It is read when the page opens and after a save here, never in between: a save sends it back as the
 * version the person worked from, so the server can refuse to overwrite a change made elsewhere meanwhile. Not kept after the page is left:
 * work must not start from an old copy. */
export const useLatest = (schemaId: string) =>
  useQuery({ queryKey: ["schema", schemaId, "latest"], queryFn: () => api.getSchema(schemaId), staleTime: Infinity, gcTime: 0, refetchOnMount: "always" });

/** An earlier version. Its content never changes, so it is read once; null or 0 reads nothing. */
export const useEarlier = (schemaId: string, version: number | null) =>
  useQuery({ queryKey: ["schema", schemaId, version], queryFn: () => api.getSchema(schemaId, version ?? undefined), enabled: !!version, staleTime: Infinity });

export const useVersions = (schemaId: string) =>
  useQuery({ queryKey: ["schema", schemaId, "versions"], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/schemas/{schema_id}/versions", at(schemaId))).versions });

/** Stores `schema` as the content of the draft that follows `base`; answers what is stored now. */
export async function saveDraft(base: DataPointSchema, schema: DataPointSchema): Promise<DataPointSchema> {
  const body = { base, schema } as S["SchemaDraftSave"]; // both are read from this API, whose request type asks for its defaults too
  return unwrap(await typedApi.PUT("/api/extraction/schemas/{schema_id}/draft", { ...at(base.schema_id), body })) as Served<S["DataPointSchema"]>;
}
