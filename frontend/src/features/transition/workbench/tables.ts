import type { KeyboardEvent } from "react";
import type { S, SchemaOverviewRow } from "../../../types";

// The texts and row behaviour the tables of the Schema Workbench share.

/** A table row that is chosen by a click, Enter or Space. */
export const choosable = (chosen: boolean, choose: () => void) => ({
  tabIndex: 0,
  "aria-selected": chosen,
  onClick: choose,
  onKeyDown: (e: KeyboardEvent) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    choose();
  },
});

/** The app's names of the workspaces a schema is used in. */
export const WORKSPACE_NAMES: Record<SchemaOverviewRow["workspace"], string> = { Argus: "Argus View", "R&D Lab": "Theme Lab", Transition: "Design Studio" };
export const STATE_NAMES: Record<SchemaOverviewRow["state"], string> = { draft: "Draft", released: "Released", "read-only": "Read-only" };

/** The rows whose schema name or one of whose field names contains `text`. */
export function matching(rows: SchemaOverviewRow[], text: string): SchemaOverviewRow[] {
  const wanted = text.trim().toLowerCase();
  return wanted ? rows.filter((r) => [r.name, ...r.field_names].some((name) => name.toLowerCase().includes(wanted))) : rows;
}

/** What a version changed: `1 added, 2 changed`, and whether runs use it today. */
export function changesText(v: S["SchemaVersion"]): string {
  const counts = ([[v.added, "added"], [v.removed, "removed"], [v.changed, "changed"]] as const).filter(([n]) => n > 0).map(([n, what]) => `${n} ${what}`);
  const text = v.version === 1 ? "First version" : counts.join(", ") || "No field changes";
  return v.current ? `${text} · Current version` : text;
}
