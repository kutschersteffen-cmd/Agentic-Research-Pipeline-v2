import type { Taxonomy } from "../types";
import { GAP } from "./gap.ts";

// The taxonomies in the list of the Schema Workbench: a name, how many activities, and the version with its status; the name links to the screen that edits it.

export type InventoryRow = { key: string; name: string; detail: string; status: string; href: string };

export const taxonomyRows = (rows: Taxonomy[]): InventoryRow[] =>
  rows.map((t) => ({ key: t.taxonomy_id ?? t.name, name: t.name, detail: `${t.theme?.activities?.length ?? 0} ${t.theme?.activities?.length === 1 ? "activity" : "activities"}`, status: `v${t.version}${GAP}${t.status}`, href: t.taxonomy_id ? `#/rdLab/theme/${encodeURIComponent(t.taxonomy_id)}` : "#/rdLab" }));
