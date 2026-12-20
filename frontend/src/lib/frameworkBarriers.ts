/** A framework's barrier matrix (spec design-studio-part2, slice 10): API calls, types and the pure helpers the Barriers page uses. */
import { typedApi, unwrap } from "../api/typedClient";
import type { S, Served } from "../types";
import { PILLARS } from "./frameworks";
import type { PillarRating } from "./frameworkAssess";

export type Barriers = Served<S["FrameworkBarriers"]>;
export type BarrierCriterion = Barriers["criteria"][number];

const fw = (framework_id: string) => ({ params: { path: { framework_id } } });

export const barriersApi = {
  get: async (framework_id: string) => unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}/barriers", fw(framework_id))) as Barriers,
  add: async (framework_id: string, body: { pillar: string; sector: string; criterion: string }) =>
    unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/barriers/criteria", { ...fw(framework_id), body })) as BarrierCriterion,
  ratifyCriterion: async (project_id: string, code: string) =>
    unwrap(await typedApi.POST("/api/transition-projects/{project_id}/barriers/criteria/{code}/ratify", { params: { path: { project_id, code } } })),
};

/** The matrix keeps H, M and L; the screens read them as the three pillar ratings. */
export const RATING_OF_CELL: Record<string, PillarRating> = { H: "supports", M: "partly", L: "blocks" };

/** The rows of each pillar in matrix order, the four pillars first and criteria without one last (only when there are any). */
export function groupByPillar(criteria: BarrierCriterion[]): { key: string | null; label: string; rows: BarrierCriterion[] }[] {
  const groups = PILLARS.map(([key, label]) => ({ key: key as string | null, label, rows: criteria.filter((c) => c.pillar === key) }));
  const loose = criteria.filter((c) => !PILLARS.some(([key]) => key === c.pillar));
  return loose.length ? [...groups, { key: null, label: "No pillar", rows: loose }] : groups;
}

/** The cell page of one criterion and region, on the framework's own project. */
export const cellHref = (code: string, region: string, framework_id: string) =>
  `#/transition/pathways/cell/${encodeURIComponent(code)}/${encodeURIComponent(region)}?fw=${encodeURIComponent(framework_id)}`;
