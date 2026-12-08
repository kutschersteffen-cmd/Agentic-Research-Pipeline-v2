import type { Taxonomy } from "../types";
import { TaxonomySchemaLine } from "./TaxonomySchemaLine";

/** Step 4 of a theme: the schema of the newest ratified version. The Schema Workbench replaces this one line when it lands. */
export function TaxonomyStepSchema({ ratified }: { ratified: Taxonomy | null }) {
  if (!ratified) return <p className="muted">The schema is generated from a ratified version. Ratify in step 3 first.</p>;
  return <TaxonomySchemaLine taxonomy={ratified} />;
}
