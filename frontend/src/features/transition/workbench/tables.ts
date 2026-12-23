import { activatable } from "../../../lib/activatable";
import type { S, SchemaDraftRow, SchemaOverviewRow } from "../../../types";

// The texts and row behaviour the tables of the Schema Workbench share.

/** A table row that is chosen by a click, Enter or Space. */
export const choosable = (chosen: boolean, choose: () => void) => ({ "aria-selected": chosen, ...activatable(choose) });

/** `1 field`, `2 fields`. */
export const countOf = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;

/** The app's names of the workspaces a schema is used in. */
export const WORKSPACE_NAMES: Record<SchemaOverviewRow["workspace"], string> = { Argus: "Argus View", "R&D Lab": "Theme Lab", Transition: "Design Studio" };
const STATE_NAMES: Record<SchemaOverviewRow["state"], string> = { draft: "Draft", released: "Released", "read-only": "Read-only" };

export const HOME = "/transition/workbench";
/** The navigation state of a schema that was made just now: its page takes the focus from the button that is gone. */
export const MADE = "made";
export const schemaPath = (schemaId: string) => `${HOME}/${encodeURIComponent(schemaId)}`;

/** The address `path` with what `search` says about where the person came from (`theme`, `return`) and `more`. */
export function keepOrigin(path: string, search: string, more: Record<string, string> = {}): string {
  const from = new URLSearchParams(search);
  const kept = new URLSearchParams(more);
  for (const key of ["theme", "return"]) if (from.get(key)) kept.set(key, from.get(key)!);
  return kept.size ? `${path}?${kept}` : path;
}

/** One line of the schema window: a schema, or a draft ARP writes or has written. */
export interface WindowRow { key: string; to: string; name: string; usedIn: string; fields: string; state: string; tone?: "working" | "ready" | "failed" }

export const schemaRow = (r: SchemaOverviewRow): WindowRow =>
  ({ key: r.schema_id, to: schemaPath(r.schema_id), name: r.name, usedIn: WORKSPACE_NAMES[r.workspace], fields: String(r.field_count), state: STATE_NAMES[r.state] });

const DRAFT_STATES = { running: ["Writing…", "working"], done: ["Ready to open", "ready"], failed: ["Failed", "failed"] } as const;
export const draftKey = (draftId: string) => `draft:${draftId}`;
export const draftRow = (d: SchemaDraftRow): WindowRow => {
  const [state, tone] = DRAFT_STATES[d.status];
  return { key: draftKey(d.draft_id), to: `${HOME}/new?draft=${encodeURIComponent(d.draft_id)}`, name: d.name, usedIn: "—", fields: "—", state, tone };
};

/** The schemas and drafts whose name or one of whose field names contains `text`. */
export function matching<T extends { name: string; field_names?: string[] }>(rows: T[], text: string): T[] {
  const wanted = text.trim().toLowerCase();
  return wanted ? rows.filter((r) => [r.name, ...(r.field_names ?? [])].some((name) => name.toLowerCase().includes(wanted))) : rows;
}

/** What a version changed: `1 added, 2 changed`, and whether runs use it today. */
export function changesText(v: S["SchemaVersion"]): string {
  const counts = ([[v.added, "added"], [v.removed, "removed"], [v.changed, "changed"]] as const).filter(([n]) => n > 0).map(([n, what]) => `${n} ${what}`);
  const text = v.version === 1 ? "First version" : counts.join(", ") || "No field changes";
  return v.current ? `${text} · Current version` : text;
}
