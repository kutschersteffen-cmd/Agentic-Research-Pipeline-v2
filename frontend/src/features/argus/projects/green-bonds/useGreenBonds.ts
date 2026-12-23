import { useMemo } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { matrixQuery, projectApi, projectKeys } from "../../../../lib/argusProjects";
import type { Project } from "../../../../types";
import { follow, presetFields, reportsOf } from "./figures";

export const PRESET = "sch_green_bond_report";

/** The bonds the project follows. */
export const useBonds = (project: Project) =>
  useQuery({ queryKey: projectKeys.bonds(project.project_id), queryFn: () => projectApi.bonds(project.project_id), staleTime: 0 });

/** The followed bonds with what the reports of their issuers say. The fields of `Green bond report` stand in the project's main schema or
 * in an add-on copied from it; `hasFields` is false when they are in neither. */
export function useGreenBonds(project: Project) {
  const bonds = useBonds(project);
  const schemas = [undefined, ...project.addons.filter((a) => a.source_schema_ref.schema_id === PRESET).map((a) => a.addon_id)];
  const { matrix, loaded, error: failed } = useQueries({
    queries: schemas.map((addon) => matrixQuery(project.project_id, addon)),
    combine: (all) => ({ matrix: all.find((q) => q.data && presetFields(q.data).size > 0)?.data, loaded: all.every((q) => !q.isPending), error: all.find((q) => q.error)?.error ?? null }),
  });
  const rows = useMemo(() => {
    const reports = matrix ? reportsOf(matrix, presetFields(matrix)) : { byCompany: new Map(), open: new Map(), readUpTo: new Map() };
    return follow(project, bonds.data ?? [], reports);
  }, [matrix, bonds.data, project]);
  return { rows, matrix, hasFields: !!matrix, loading: bonds.isPending || !loaded, error: bonds.error ?? failed };
}
export type GreenBonds = ReturnType<typeof useGreenBonds>;

/** Whether the preset can be copied: `null` while that is not known. */
export function usePresetState(): { saved: boolean; released: boolean } | null {
  const { data } = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const row = data?.find((s) => s.schema_id === PRESET);
  return data ? { saved: !!row, released: row?.latest_released_version != null } : null;
}
