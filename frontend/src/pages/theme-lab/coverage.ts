import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema.gen";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "../theme-builder/address";

export type Coverage = components["schemas"]["Coverage"];

export const useCoverage = (t: ThemeRef, enabled: boolean) =>
  useQuery({
    queryKey: ["theme-builder", "coverage", t.taxonomyId, t.version],
    enabled,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/coverage", { params: { path: { taxonomy_id: t.taxonomyId, version: t.version } } })),
  });
