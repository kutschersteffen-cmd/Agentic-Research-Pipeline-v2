import type { RunManifest } from "../types.ts";
import type { InboxTask } from "./inbox.ts";
import { REVIEWABLE_RUN_TYPES, runTypeLabel } from "./runs.ts";
import { GAP } from "./gap.ts";

export type PaletteItem = { label: string; hint?: string; href: string };

/** A run in the palette opens where its decisions are made, else on its own row in Run History. */
export const runItem = (r: RunManifest): PaletteItem => ({
  label: `${runTypeLabel(r.run_type)} ${r.run_id}`,
  hint: "Run",
  href: REVIEWABLE_RUN_TYPES.has(r.run_type)
    ? `#/review/${r.run_type}/${r.run_id}`
    : `#/history/${encodeURIComponent(r.run_id)}`,
});

/** A task that waits for the person, found by its title or by what it is about. */
export const taskItem = (t: Pick<InboxTask, "id" | "title" | "about">): PaletteItem => ({
  label: t.title, hint: t.about ? `Inbox${GAP}${t.about}` : "Inbox", href: `#/inbox?task=${encodeURIComponent(t.id)}`,
});

// Old screen name and where it goes now.
const OLD_NAMES: { name: string; to: string }[] = [
  { name: "Needs you", to: "#/inbox" },
  { name: "Company ledger", to: "#/companies" },
  { name: "Portfolio analytics", to: "#/portfolios" },
  { name: "Monitor", to: "#/argus" },
  { name: "Run History", to: "#/argus/runs" },
  { name: "Inspector", to: "#/argus/inspector" },
  { name: "Walkthrough", to: "#/argus/inspector" },
  { name: "Theme Radar", to: "#/emergingThemes" },
  { name: "Define theme", to: "#/rdLab/graph" },
  { name: "Theme Builder", to: "#/rdLab" },
  { name: "Taxonomies", to: "#/rdLab" },
  { name: "Review Queue", to: "#/stewardship/review" },
  { name: "Presentations & Reports", to: "#/agent?mode=presentation" },
  { name: "RFP Answers", to: "#/agent?mode=rfp" },
  { name: "Agent ARP", to: "#/agent" },
  { name: "Background agents", to: "#/backgroundAgents" },
];

// The actions that open the palette's list.
const ACTIONS: { name: string; to: string }[] = [
  { name: "Start extraction", to: "#/argus/new" },
  { name: "New theme", to: "#/rdLab/graph" },
  { name: "Match companies", to: "#/rdLab/companies" },
  { name: "New note", to: "#/agent" },
  { name: "Thematic universes", to: "#/engagements/universes" },
];

/** The palette's list: the actions, then the old screen names (each going where its job is done now), then `pages` that no old name
 * replaces, then the `tasks` that wait, then `runs`. An empty or unmatched query lists them in that order. */
export function paletteItems(pages: PaletteItem[], runs: PaletteItem[], tasks: PaletteItem[] = []): PaletteItem[] {
  const names = new Set(OLD_NAMES.map((o) => o.name.toLowerCase()));
  return [
    ...ACTIONS.map((a) => ({ label: a.name, href: a.to })),
    ...OLD_NAMES.map((o) => ({ label: o.name, href: o.to })),
    ...pages.filter((p) => !names.has(p.label.toLowerCase())),
    ...tasks,
    ...runs,
  ];
}
