import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { components } from "../../../api/schema.gen";
import { typedApi, unwrap } from "../../../api/typedClient";
import { errorDetail } from "../../../lib/themeLayers";
import type { ThemeRef } from "../../theme-builder/address";
import { latestKey } from "../../../features/transition/workbench/queries";
import { approveSchema } from "../../theme-builder/themeApi";
import { storing, afterwards } from "../../../lib/storing";

type Schemas = components["schemas"];
export type Draft = Schemas["SchemaDraftView"];
export type DraftGroup = Schemas["DraftGroup"];
export type DraftValue = Schemas["DraftValue"];
export type Field = Schemas["FieldDefinition"];
/** One change to the draft; the window adds `base` and `choice_version` itself. */
export type Change = Partial<Pick<Schemas["SchemaDraftChange"], "preset" | "all" | "activity" | "values" | "reset" | "source" | "schema_id" | "version">>;

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
export const draftKey = (t: ThemeRef) => ["theme-builder", "schema-draft", t.taxonomyId, t.version];

export const useDraft = (t: ThemeRef) =>
  useQuery({ queryKey: draftKey(t), queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/schema-draft", { params: at(t) })) });

/** The refusal that says another person was faster. */
export const isStale = (e: unknown) => /was changed since you opened it/.test(errorDetail(e));

const keep = (qc: QueryClient, t: ThemeRef, draft: Draft) => {
  qc.setQueryData(draftKey(t), draft);
  void qc.invalidateQueries({ queryKey: ["theme-builder"], predicate: (q) => q.queryKey[1] !== "schema-draft" });
};

/** One change at a time, in the order they were made; each is sent with what the page read last, so a quick second click is no stale one. */
export function useChange(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    scope: { id: `schema-draft-${t.taxonomyId}-${t.version}` },
    mutationFn: async (change: Change) => {
      const now = qc.getQueryData<Draft>(draftKey(t));
      if (!now) throw new Error("The draft is not loaded.");
      return storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/schema-draft", { params: at(t), body: { ...change, base: now.schema, choice_version: now.choice_version } })));
    },
    onSuccess: (draft) => keep(qc, t, draft),
  });
}

/** Adds the standard rules a schema from before lacks, and brings the values to the template's wording; answers with the draft and how many rules were added. */
export function useAddStandard(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/schema-draft/standard-rules", { params: at(t) }))),
    onSuccess: (done) => {
      keep(qc, t, done.draft);
      void qc.invalidateQueries({ queryKey: latestKey(done.draft.schema.schema_id!) }); // the list of the rules reads the schema itself
    },
  });
}

export function useDiscard(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const now = qc.getQueryData<Draft>(draftKey(t));
      return storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/schema-draft/discard", { params: at(t), body: { choice_version: now?.choice_version ?? 0 } })));
    },
    onSuccess: (draft) => keep(qc, t, draft),
  });
}

export function useApprove(t: ThemeRef) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => approveSchema(t),
    onSettled: (_, error) => afterwards(error, qc.invalidateQueries({ queryKey: ["theme-builder"] })),
  });
}

/** The released schemas a person may take the values from (with their number of values). */
export const useSchemas = (enabled: boolean) =>
  useQuery({ queryKey: ["schema-window", "released"], enabled, queryFn: async () => (await api.listSchemas()).filter((s) => s.release_flag) });
