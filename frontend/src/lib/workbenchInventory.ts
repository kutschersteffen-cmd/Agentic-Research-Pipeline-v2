import { schemaHref } from "./schemaAddress.ts";
import type { SchemaOverviewRow, Taxonomy } from "../types";

// What Design Studio holds, one table per kind (spec research-workbench, slice 9; prototype `#methods`):
// every row is a name, a detail and a status, and links to the screen that edits it.

export type InventoryRow = { key: string; name: string; detail: string; status: string; href: string };
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

export const schemaRows = (rows: SchemaOverviewRow[]): InventoryRow[] =>
  rows.map((r) => ({ key: r.schema_id, name: r.name, detail: plural(r.field_count, "field"), status: `v${r.latest_version} · ${r.state}`, href: schemaHref(r.schema_id) }));

export const taxonomyRows = (rows: Taxonomy[]): InventoryRow[] =>
  rows.map((t) => ({ key: t.taxonomy_id ?? t.name, name: t.name, detail: `${t.theme?.activities?.length ?? 0} ${t.theme?.activities?.length === 1 ? "activity" : "activities"}`, status: `v${t.version} · ${t.status}`, href: t.taxonomy_id ? `#/rdLab/theme/${encodeURIComponent(t.taxonomy_id)}` : "#/rdLab" }));
