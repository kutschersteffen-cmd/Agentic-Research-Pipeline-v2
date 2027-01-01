import { queryOptions, useQuery, type QueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { isNotFound } from "../../../lib/apiError";
import { referenceLibraryApi } from "../../../lib/referenceLibrary";
import { schemaDraftsQuery } from "../../data_hub/definitions/useSchemaDraft";
import type { DataPointSchema, FormulaRule, S, SchemaDraft, Served } from "../../../types";
import { storing, readFirst } from "../../../lib/storing";

// What the Schema Workbench reads and writes on the server.

const at = (schema_id: string) => ({ params: { path: { schema_id } } });

/** The latest version of a schema. It is read when the page opens and after a save here, never in between: a save sends it back as the
 * version the person worked from, so the server can refuse to overwrite a change made elsewhere meanwhile. Not kept after the page is left:
 * work must not start from an old copy. */
export const useLatest = (schemaId: string) =>
  useQuery({ queryKey: latestKey(schemaId), queryFn: () => api.getSchema(schemaId), staleTime: Infinity, gcTime: 0, refetchOnMount: "always" });

/** The uploaded file a schema was drafted from, null when it was made another way. That never changes, so it is read once. */
export const useSource = (schemaId: string) =>
  useQuery({ queryKey: ["schema-source", schemaId], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/schemas/{schema_id}/source", at(schemaId))), staleTime: Infinity }).data;

/** An earlier version. Its content never changes, so it is read once; null or 0 reads nothing. */
export const useEarlier = (schemaId: string, version: number | null) =>
  useQuery({ queryKey: ["schema", schemaId, version], queryFn: () => api.getSchema(schemaId, version ?? undefined), enabled: !!version, staleTime: Infinity });

export const useVersions = (schemaId: string) =>
  useQuery({ queryKey: ["schema", schemaId, "versions"], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/schemas/{schema_id}/versions", at(schemaId))).versions });

/** Stores `schema` as the content of the draft that follows `base`; answers what is stored now. */
export async function saveDraft(base: DataPointSchema, schema: DataPointSchema): Promise<DataPointSchema> {
  const body = { base, schema } as S["SchemaDraftSave"]; // both are read from this API, whose request type asks for its defaults too
  return storing(async () => unwrap(await typedApi.PUT("/api/extraction/schemas/{schema_id}/draft", { ...at(base.schema_id), body })) as Served<S["DataPointSchema"]>);
}

export const latestKey = (schemaId: string) => ["schema", schemaId, "latest"];

/** After a write (a theme shows its schema too): `saved` is the latest version now, and everything else read about schemas is read again. Ends when that is read. */
export async function keepLatest(client: QueryClient, saved: DataPointSchema): Promise<void> {
  client.setQueryData(latestKey(saved.schema_id), saved);
  await refreshSchema(client, saved.schema_id);
}
export const refreshSchema = (client: QueryClient, schemaId: string) =>
  Promise.all([["schema", schemaId], ["schema-overview"], ["schema-cards"], ["theme-builder"]].map((queryKey) => client.invalidateQueries({ queryKey })));

/** The extraction runs of any version, newest first. */
export const useRuns = (schemaId: string) => useQuery({ queryKey: ["schema-runs", schemaId], queryFn: () => api.schemaRuns(schemaId) });

const ofVersion = (schema_id: string, version: number) => ({ params: { path: { schema_id, version } } });

/** The answers of the latest test of a version, null when it has none; read again while the test runs. */
export const answersQuery = (schemaId: string, version: number) =>
  queryOptions({
    queryKey: ["schema-trial-answers", schemaId, version],
    queryFn: async () => {
      try {
        return unwrap(await typedApi.GET("/api/extraction/schemas/{schema_id}/versions/{version}/trial-answers", ofVersion(schemaId, version)));
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
    // `Stop` takes a few seconds to reach a company that is being read; one that finishes in that time still counts.
    retry: false, refetchInterval: ({ state: { data } }) => (data?.state === "running" || (data?.state === "stopped" && data.companies.some((c) => c.state === "reading")) ? 2000 : false),
  });

export const stopTest = (schemaId: string, version: number) =>
  storing(async () => unwrap(await typedApi.POST("/api/extraction/schemas/{schema_id}/versions/{version}/trials/stop", ofVersion(schemaId, version))));

export type FormulaText = Pick<S["FormulaCheck"], "formula" | "only_if" | "sectors" | "examples">;
/** What the server says about a formula rule: one being typed (`text`) or a stored one (`rule`). */
export const formulaQuery = (schema: DataPointSchema, body: { text: FormulaText } | { rule: FormulaRule }) =>
  queryOptions({
    queryKey: ["rule-formula", schema.fields, body], staleTime: Infinity, gcTime: 60_000,
    queryFn: async () => {
      const sent = { schema, ...("text" in body ? body.text : { rule: body.rule }) } as S["FormulaCheck"]; // read from this API, whose request type asks for its defaults too
      return unwrap(await typedApi.POST("/api/extraction/rules/formula/check", { body: sent }));
    },
  });

export const draftFormula = async (schema: DataPointSchema, text: string) =>
  unwrap(await typedApi.POST("/api/extraction/rules/formula/draft", { body: { schema, text } as S["FormulaDraftRequest"] }));

const DAY = 86_400_000;

/** The caller's drafts that are being written or ready, and the ones that failed in the last day: nobody can remove a failed one, and
 * older ones would fill the schema window. Read again while one is being written. */
export const useDrafts = () =>
  useQuery({
    ...schemaDraftsQuery,
    select: ({ drafts }) => drafts.filter((d) => d.status !== "failed" || Date.now() - Date.parse(d.created_at) < DAY),
  });

export const describeSchema = async (body: S["DescriptionDraft"]) => unwrap(await typedApi.POST("/api/extraction/schemas/draft-from-text", { body }));

export const stopDraft = (draft_id: string) => storing(async () => unwrap(await typedApi.POST("/api/extraction/schema-drafts/{draft_id}/cancel", { params: { path: { draft_id } } })));

/** Registers a finished draft as v1 and marks it saved. Safe to repeat: a draft that is registered already is only marked. */
export async function openDraft(draft: SchemaDraft): Promise<void> {
  const schema = draft.schema!;
  const there = await readFirst(async () => (await api.schemasOverview()).some((s) => s.schema_id === draft.schema_id) && await api.getSchema(draft.schema_id));
  if (there && there.fields[0]?.field_id !== schema.fields[0]?.field_id) {
    throw new Error(`A schema with id ${draft.schema_id} was made meanwhile. Start the draft again under another name.`);
  }
  if (!there) await api.registerSchema(schema, 0);
  await api.markSchemaDraftSaved(draft.draft_id, draft.schema_id);
}

// The Reference Library is part of the app's release, so it is read once.
export const useLibrary = () => useQuery({ queryKey: ["design-studio", "reference-library"], queryFn: () => referenceLibraryApi.getLibrary(), staleTime: Infinity });
/** Every activity, under the key of the Reference Library page without a filter. */
export const useActivities = (enabled: boolean) =>
  useQuery({ queryKey: ["design-studio", "eu-taxonomy", "", "", "", ""], queryFn: () => referenceLibraryApi.getEuTaxonomy(), staleTime: Infinity, enabled });

/** The fields ARP builds for one EU Taxonomy activity, as a schema to copy. */
export const activitySchema = (activity_id: number) =>
  queryOptions({
    queryKey: ["design-studio", "eu-taxonomy", "schema", activity_id], staleTime: Infinity,
    queryFn: async () => {
      const { schema_id, name, description, fields } = unwrap(
        await typedApi.POST("/api/design-studio/reference-library/eu-taxonomy/{activity_id}/schema-draft", { params: { path: { activity_id } } }));
      return { schema_id, name, description, fields } as DataPointSchema;
    },
  });

/** An unregistered schema with one field per picked indicator. */
export const indicatorSchema = async (body: S["IndicatorSchemaDraft"]) =>
  unwrap(await typedApi.POST("/api/design-studio/reference-library/schema-draft", { body })) as Served<S["DataPointSchema"]>;

/** The name of the theme a person comes from (`?theme=<id>`): the one of its latest version. */
export function useThemeName(themeId: string | null): string | null {
  const theme = useQuery({ queryKey: ["taxonomy-versions", themeId], queryFn: () => api.listTaxonomyVersions(themeId!), enabled: !!themeId, retry: false });
  const versions = theme.data?.versions ?? [];
  return versions.length ? versions.reduce((a, v) => (v.version > a.version ? v : a)).name : null;
}

/** Every schema as a card of the crate. */
export const cardsQuery = queryOptions({ queryKey: ["schema-cards"], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/schema-cards")) });

/** The one template every schema is filled by. It only changes with the app. */
export const templateQuery = queryOptions({
  queryKey: ["schema-template"], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/schema-template")), staleTime: Infinity,
});

/** The values about one activity that a schema can start with, in their groups. */
export const readyValuesQuery = queryOptions({
  queryKey: ["ready-made-values"], queryFn: async () => unwrap(await typedApi.GET("/api/extraction/ready-made/activity")), staleTime: Infinity,
});
export const readyMadeSchema = async (body: S["ActivitySchemaRequest"]) =>
  unwrap(await typedApi.POST("/api/extraction/ready-made/activity", { body })) as Served<S["DataPointSchema"]>;
