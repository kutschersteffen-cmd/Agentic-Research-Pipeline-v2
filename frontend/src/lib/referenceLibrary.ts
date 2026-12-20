import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";

export type ReferenceFramework = components["schemas"]["ReferenceFramework"];
export type ReferenceIndicator = components["schemas"]["ReferenceIndicator"];
export type StandardGuide = components["schemas"]["StandardGuide"];
export type ReferenceLibraryResponse = components["schemas"]["ReferenceLibraryResponse"];
export type CrosswalkEdge = components["schemas"]["CrosswalkEdge"];
export type CrosswalkResponse = components["schemas"]["CrosswalkResponse"];
export type EuTaxonomyActivity = components["schemas"]["EuTaxonomyActivity"];
export type EuTaxonomyListResponse = components["schemas"]["EuTaxonomyListResponse"];
export type EuTaxonomySchemaDraftResponse = components["schemas"]["EuTaxonomySchemaDraftResponse"];
export type CustomIndicatorCreate = components["schemas"]["CustomIndicatorCreate"];
export type CanvasGraph = components["schemas"]["CanvasGraph"];
export type CanvasTemplate = components["schemas"]["CanvasTemplate"];

export const referenceLibraryApi = {
  getLibrary: async (params?: { framework?: string; domain?: string; q?: string }) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library", { params: { query: params } })),

  getCrosswalk: async (framework?: string) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library/crosswalk", { params: { query: framework ? { framework } : undefined } })),

  getEuTaxonomy: async (params?: { objective?: string; sector?: string; nace?: string; q?: string }) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library/eu-taxonomy", { params: { query: params } })),

  buildEuTaxSchemaDraft: async (activityId: number) =>
    unwrap(
      await typedApi.POST("/api/design-studio/reference-library/eu-taxonomy/{activity_id}/schema-draft", {
        params: { path: { activity_id: activityId } },
      }),
    ),

  installEuTaxSchema: async (activityId: number) =>
    unwrap(
      await typedApi.POST("/api/design-studio/reference-library/eu-taxonomy/{activity_id}/install-schema", {
        params: { path: { activity_id: activityId } },
      }),
    ),

  addCustomIndicator: async (body: CustomIndicatorCreate) =>
    unwrap(await typedApi.POST("/api/design-studio/reference-library/custom-indicators", { body })),

  listCanvasTemplates: async () =>
    unwrap(await typedApi.GET("/api/design-studio/canvas-templates")),

  validateCanvas: async (frameworkId: string, version: number, graph: CanvasGraph) =>
    unwrap(
      await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions/{version}/canvas/validate", {
        params: { path: { framework_id: frameworkId, version } },
        body: { graph },
      }),
    ),

  compareParadigms: async (frameworkId: string, version: number, componentScores: Record<string, number>, powerMeanP?: number) =>
    unwrap(
      await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions/{version}/compare-paradigms", {
        params: { path: { framework_id: frameworkId, version } },
        body: { component_scores: componentScores, power_mean_p: powerMeanP ?? null },
      }),
    ),

  whatIf: async (frameworkId: string, ref: string, overrides: Record<string, unknown>, scoring?: components["schemas"]["FrameworkScoring"]) =>
    unwrap(
      await typedApi.POST("/api/design-studio/frameworks/{framework_id}/companies/{ref}/what-if", {
        params: { path: { framework_id: frameworkId, ref } },
        body: { overrides, scoring: scoring ?? null },
      }),
    ),

  specMdUrl: (frameworkId: string, version?: number) => {
    const base = (import.meta.env.VITE_API_BASE ?? "http://localhost:8000").replace(/\/$/, "");
    const q = version ? `?version=${version}` : "";
    return `${base}/api/design-studio/frameworks/${encodeURIComponent(frameworkId)}/spec.md${q}`;
  },

  reportMdUrl: (frameworkId: string, ref: string) => {
    const base = (import.meta.env.VITE_API_BASE ?? "http://localhost:8000").replace(/\/$/, "");
    return `${base}/api/design-studio/frameworks/${encodeURIComponent(frameworkId)}/companies/${encodeURIComponent(ref)}/report.md`;
  },
};
