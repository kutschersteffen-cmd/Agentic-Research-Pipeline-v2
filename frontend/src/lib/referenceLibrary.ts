import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { storing } from "./storing";

export type ReferenceFramework = components["schemas"]["ReferenceFramework"];
export type ReferenceIndicator = components["schemas"]["ReferenceIndicator"];
export type StandardGuide = components["schemas"]["StandardGuide"];
export type EuTaxonomyActivity = components["schemas"]["EuTaxonomyActivity"];

export const referenceLibraryApi = {
  getLibrary: async (params?: { framework?: string; domain?: string; q?: string }) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library", { params: { query: params } })),

  getCrosswalk: async (framework?: string) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library/crosswalk", { params: { query: framework ? { framework } : undefined } })),

  getEuTaxonomy: async (params?: { objective?: string; sector?: string; nace?: string; q?: string }) =>
    unwrap(await typedApi.GET("/api/design-studio/reference-library/eu-taxonomy", { params: { query: params } })),

  installEuTaxSchema: (activityId: number) =>
    storing(async () => unwrap(
      await typedApi.POST("/api/design-studio/reference-library/eu-taxonomy/{activity_id}/install-schema", {
        params: { path: { activity_id: activityId } },
      }),
    )),
};
