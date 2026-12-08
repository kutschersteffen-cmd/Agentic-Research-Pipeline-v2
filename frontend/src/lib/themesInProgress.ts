import type { Dossier, Taxonomy } from "../types";
import { dossierHref, stepSegments } from "./dossiers.ts";
import { taxonomySteps, type StepsInput } from "./taxonomySteps.ts";

export interface ProgressRow { name: string; href: string; step: string; waitingOn: string }

/** The R&D Lab Overview's "Themes in progress" (spec rd-lab-stepper D9): every active dossier, then every taxonomy no dossier links to.
 * `taxonomies` are the latest versions; `graphs` maps a taxonomy id to the graph of that version. */
export function themesInProgress(dossiers: Dossier[], taxonomies: Taxonomy[], graphs: Record<string, StepsInput["graph"]>): ProgressRow[] {
  const linked = new Set(dossiers.map((d) => d.taxonomy_id));
  const fromDossiers = dossiers.map((d) => {
    const { current, waitingOn } = stepSegments(d.steps);
    return { name: d.name, href: dossierHref(d.dossier_id), step: current, waitingOn };
  });
  const fromTaxonomies = taxonomies
    .filter((t) => !linked.has(t.taxonomy_id))
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((t) => {
      const { steps, current } = taxonomySteps({ versions: [t], graph: graphs[t.taxonomy_id ?? ""] ?? null, schema: undefined });
      const step = steps.find((s) => s.id === current)!;
      return { name: t.name, href: `#/taxonomy/theme/${encodeURIComponent(t.taxonomy_id ?? "")}`, step: `2 · Define theme · ${step.title}`, waitingOn: step.line };
    });
  return [...fromDossiers, ...fromTaxonomies];
}
