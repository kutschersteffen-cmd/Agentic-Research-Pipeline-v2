import type { Taxonomy } from "../types";
import { TaxonomySchemaLine } from "./TaxonomySchemaLine";

/** The last step of a theme: the schema of the newest ratified version, and the way to the Schema Workbench page (no builder here). */
export function TaxonomyStepSchema({ ratified }: { ratified: Taxonomy | null }) {
  if (!ratified) return <p className="muted">The schema is generated from a ratified version. Ratify in Check and send first.</p>;
  return <TaxonomySchemaLine taxonomy={ratified} flow />;
}
