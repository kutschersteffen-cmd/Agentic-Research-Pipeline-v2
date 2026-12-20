import { API_BASE } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";

export type ReferenceFramework = components["schemas"]["ReferenceFramework"];
export type ReferenceIndicator = components["schemas"]["ReferenceIndicator"];
export type StandardGuide = components["schemas"]["StandardGuide"];
export type EuTaxonomyActivity = components["schemas"]["EuTaxonomyActivity"];
export type EuTaxonomySchemaDraftResponse = components["schemas"]["EuTaxonomySchemaDraftResponse"];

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

  listCanvasTemplates: async () =>
    unwrap(await typedApi.GET("/api/design-studio/canvas-templates")),

  specMdUrl: (frameworkId: string, version?: number) => {
    const q = version ? `?version=${version}` : "";
    return `${API_BASE}/api/design-studio/frameworks/${encodeURIComponent(frameworkId)}/spec.md${q}`;
  },

  reportMdUrl: (frameworkId: string, ref: string) => {
    return `${API_BASE}/api/design-studio/frameworks/${encodeURIComponent(frameworkId)}/companies/${encodeURIComponent(ref)}/report.md`;
  },
};
