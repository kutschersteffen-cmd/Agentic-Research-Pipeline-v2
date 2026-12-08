import { api } from "../api/client";
import type { Taxonomy } from "../types";

/** The schema of a ratified taxonomy version: null when none was generated (404). One cache entry per version, shared with the stepper's step 4. */
export const taxonomySchemaQuery = (taxonomy: Taxonomy) => ({
  queryKey: ["taxonomy-schema", taxonomy.taxonomy_id, taxonomy.version],
  queryFn: () =>
    api.getTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version).catch((err: Error) => {
      if (err.message.startsWith("404")) return null;
      throw err;
    }),
  enabled: taxonomy.status === "ratified",
  retry: false,
});
