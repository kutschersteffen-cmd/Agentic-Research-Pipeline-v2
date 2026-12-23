import { useCallback, useState } from "react";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { errorDetail } from "../../../lib/barrier";
import { projectApi, projectKeys, putProject, rulesChange } from "../../../lib/argusProjects";
import type { ArgusProfileOverrides, DataPointSchema, Project, ProjectSource, ReviewRules, SchemaRef } from "../../../types";

export type SetupSection = "companies" | "documents" | "checks" | "review" | "settings";
/** What Setup can change; a key is only there while it was edited and is not stored yet. */
export interface SetupEdits {
  sources: ProjectSource[];
  autoRun: boolean;
  kinds: Project["document_kinds"];
  review: ReviewRules;
  settings: ArgusProfileOverrides;
}
type Schemas = Record<string, DataPointSchema>;
interface Part { section: SetupSection; save: () => Promise<Project>; stored: () => void }

/** The key of the project's main schema among `schemas`; an add-on's is its id. */
export const MAIN = "main";
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

const schemaRefs = (project: Project): [key: string, ref: SchemaRef][] =>
  [...(project.schema_ref ? [[MAIN, project.schema_ref] as [string, SchemaRef]] : []), ...project.addons.map((a) => [a.addon_id, a.schema_ref] as [string, SchemaRef])];

/** The Setup page's working copy of a project: what is stored with the edits over it. It lives above the page and its sub-pages, so
 * leaving Setup for `Add companies` keeps the edits. `save` stores every changed part; a refused one keeps its edits and its message. */
export function useSetupDraft(project: Project) {
  const queryClient = useQueryClient();
  const id = project.project_id;
  const [edits, setEdits] = useState<Partial<SetupEdits>>({});
  const [schemaEdits, setSchemaEdits] = useState<Schemas>({});
  const [errors, setErrors] = useState<Partial<Record<SetupSection, string>>>({});
  const [saved, setSaved] = useState(false);

  const refs = schemaRefs(project);
  const queries = useQueries({
    queries: refs.map(([, ref]) => ({ queryKey: [...projectKeys.one(id), "schema", ref.schema_id, ref.version], queryFn: () => api.getSchema(ref.schema_id, ref.version), staleTime: Infinity })),
  });
  const stored: Schemas = Object.fromEntries(refs.flatMap(([key], i) => (queries[i].data ? [[key, queries[i].data]] : [])));

  const now: SetupEdits = {
    sources: edits.sources ?? project.setup.sources, autoRun: edits.autoRun ?? project.setup.auto_run,
    kinds: edits.kinds ?? project.document_kinds, review: edits.review ?? project.review, settings: edits.settings ?? project.settings,
  };

  const edit = useCallback((change: Partial<SetupEdits>) => { setSaved(false); setEdits((e) => ({ ...e, ...change })); }, []);
  const editSchema = useCallback((key: string, next: DataPointSchema) => { setSaved(false); setSchemaEdits((e) => ({ ...e, [key]: next })); }, []);
  const drop = (key: keyof SetupEdits) => () => setEdits(({ [key]: _stored, ...rest }) => rest);
  const dropSchema = (key: string) => () => setSchemaEdits(({ [key]: _stored, ...rest }) => rest);

  const parts: Part[] = [];
  const part = (section: SetupSection, changed: boolean, save: Part["save"], storedNow: Part["stored"]) => { if (changed) parts.push({ section, save, stored: storedNow }); };
  part("companies", !same(now.sources, project.setup.sources), () => projectApi.saveSetup(id, { sources: now.sources }), drop("sources"));
  part("documents", now.autoRun !== project.setup.auto_run, () => projectApi.saveSetup(id, { auto_run: now.autoRun }), drop("autoRun"));
  part("documents", !same(now.kinds, project.document_kinds), () => projectApi.patch(id, { document_kinds: now.kinds }), drop("kinds"));
  for (const [key] of refs) {
    const change = stored[key] && schemaEdits[key] ? rulesChange(stored[key], schemaEdits[key]) : {};
    part("checks", Object.keys(change).length > 0, () => (key === MAIN ? projectApi.saveRules(id, change) : projectApi.saveAddonRules(id, key, change)), dropSchema(key));
  }
  part("review", !same(now.review, project.review), () => projectApi.saveReview(id, now.review), drop("review"));
  part("settings", !same(now.settings, project.settings), () => projectApi.patch(id, { settings: now.settings }), drop("settings"));

  const saving = useMutation({
    mutationFn: async () => {
      const refused: Partial<Record<SetupSection, string>> = {};
      for (const p of parts) { // one after the other: each answer holds the project as the ones before left it
        try {
          const next = await p.save();
          queryClient.setQueryData(projectKeys.one(id), next);
          p.stored();
        } catch (e) {
          refused[p.section] = errorDetail(e as Error);
        }
      }
      return refused;
    },
    onSuccess: (refused) => {
      setErrors(refused);
      setSaved(Object.keys(refused).length === 0);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
  const discard = () => { setEdits({}); setSchemaEdits({}); setErrors({}); setSaved(false); };
  /** A project a request of its own answered with (a copied schema, an add-on, taken changes). */
  const replace = useCallback((next: Project) => putProject(queryClient, next), [queryClient]);

  return {
    project, now, edit, editSchema, errors, saved, discard, replace,
    schemas: { ...stored, ...Object.fromEntries(Object.entries(schemaEdits).filter(([key]) => key in stored)) } as Schemas,
    schemaError: queries.find((q) => q.error)?.error ?? null,
    checksChanged: parts.some((p) => p.section === "checks"),
    dirty: parts.length > 0, saving: saving.isPending, save: () => saving.mutate(),
  };
}
export type SetupDraft = ReturnType<typeof useSetupDraft>;
