import { useQueries } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { projectKeys } from "../../../lib/argusProjects";
import type { FieldDefinition, Project } from "../../../types";

/** A field of the project's main schema or one of its add-ons. */
export interface ProjectField { field: FieldDefinition; addonId: string | null; schemaName: string }

/** The fields of the project's schemas, the main one first, and the names of their object types by id; `ready` is false while one of them loads. */
export function useProjectFields(project: Project): { fields: ProjectField[]; objectTypes: Record<string, string>; ready: boolean } {
  const refs = [
    ...(project.schema_ref ? [{ addonId: null, ref: project.schema_ref, name: "Main schema" }] : []),
    ...(project.addons ?? []).map((a) => ({ addonId: a.addon_id, ref: a.schema_ref, name: a.label })),
  ];
  const id = project.project_id;
  const loaded = useQueries({
    queries: refs.map(({ ref }) => ({ queryKey: [...projectKeys.one(id), "schema", ref.schema_id, ref.version], queryFn: () => api.getSchema(ref.schema_id, ref.version), staleTime: Infinity })),
  });
  return {
    fields: refs.flatMap(({ addonId, name }, i) => (loaded[i].data?.fields ?? []).map((field) => ({ field, addonId, schemaName: name }))),
    objectTypes: Object.fromEntries(loaded.flatMap((q) => (q.data?.object_types ?? []).map((t) => [t.type_id, t.name]))),
    ready: loaded.every((q) => !q.isPending),
  };
}

/** A field a calculation can fill: a number or a text with one value per company that no formula of the schema already works out. */
export const canBeCalculated = (f: FieldDefinition) =>
  !f.computed_from && !f.derived_rule && !f.object_type && ["number", "currency_amount", "percentage", "string"].includes(f.data_type);
