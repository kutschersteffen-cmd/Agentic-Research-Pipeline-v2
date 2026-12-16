import type { RunManifest } from "../types.ts";
import { REVIEWABLE_RUN_TYPES, runTypeLabel } from "./runs.ts";

export type PaletteItem = { label: string; hint?: string; href: string };

/** A run in the palette opens where its decisions are made, else on its own row in Run History. */
export const runItem = (r: RunManifest): PaletteItem => ({
  label: `${runTypeLabel(r.run_type)} ${r.run_id}`,
  hint: "Run",
  href: REVIEWABLE_RUN_TYPES.has(r.run_type)
    ? `#/review/${r.run_type}/${encodeURIComponent(r.run_id)}`
    : `#/history/${encodeURIComponent(r.run_id)}`,
});

/** The slices of spec research-workbench that are on `main`. A slice adds its number here when it merges: an old name then
 * goes to its new page instead of the address it had until then. */
const LANDED_SLICES: ReadonlySet<number> = new Set([1, 2, 3, 4, 5, 6, 8]);

// Old screen name, where it goes, where it goes until slice `slice` is on main (spec research-workbench, slice 1).
const OLD_NAMES: { name: string; to: string; until: string; slice: number | null }[] = [
  { name: "Needs you", to: "#/inbox", until: "#/review", slice: 2 },
  { name: "Company ledger", to: "#/companies", until: "#/argus/ledger", slice: 3 },
  { name: "Portfolio analytics", to: "#/portfolios", until: "#/portfolio-monitoring", slice: 4 },
  { name: "Monitor", to: "#/argus/monitor", until: "#/argus/monitor", slice: 5 },
  { name: "Run History", to: "#/argus/runs", until: "#/history", slice: 5 },
  { name: "Inspector", to: "#/argus/inspector", until: "#/argus/inspector", slice: null },
  { name: "Walkthrough", to: "#/argus/inspector", until: "#/argus/walkthrough", slice: 5 },
  { name: "Theme Radar", to: "#/emergingThemes", until: "#/emergingThemes", slice: null },
  { name: "Define theme", to: "#/rdLab/new", until: "#/taxonomy", slice: 6 },
  { name: "Theme Builder", to: "#/rdLab/match", until: "#/theme", slice: 6 },
  { name: "Review Queue", to: "#/stewardship/review", until: "#/stewardship/review", slice: null },
  { name: "Presentations & Reports", to: "#/agent?mode=presentation", until: "#/reporting", slice: 8 },
  { name: "RFP Answers", to: "#/agent?mode=rfp", until: "#/rfp", slice: 8 },
  { name: "Agent", to: "#/agent", until: "#/agent", slice: null },
  { name: "Background Agents", to: "#/backgroundAgents", until: "#/backgroundAgents", slice: null },
];

// The actions that open the palette's list: name, where, and where until slice `slice` is on main.
const ACTIONS: { name: string; to: string; until?: string; slice?: number }[] = [
  { name: "Start extraction", to: "#/argus/new" },
  { name: "New theme", to: "#/rdLab/new", until: "#/taxonomy", slice: 6 },
  { name: "Match companies", to: "#/rdLab/match", until: "#/theme", slice: 6 },
  { name: "New note", to: "#/agent" },
];

const where = (to: string, until: string | undefined, slice: number | null | undefined, landed: ReadonlySet<number>) =>
  slice == null || landed.has(slice) ? to : (until ?? to);

/** The palette's list: the actions, then the old screen names (each going where its job is done now), then `pages` that no old name
 * replaces, then `runs`. An empty or unmatched query lists them in that order. */
export function paletteItems(pages: PaletteItem[], runs: PaletteItem[], landed: ReadonlySet<number> = LANDED_SLICES): PaletteItem[] {
  const names = new Set(OLD_NAMES.map((o) => o.name.toLowerCase()));
  return [
    ...ACTIONS.map((a) => ({ label: a.name, href: where(a.to, a.until, a.slice, landed) })),
    ...OLD_NAMES.map((o) => ({ label: o.name, href: where(o.to, o.until, o.slice, landed) })),
    ...pages.filter((p) => !names.has(p.label.toLowerCase())),
    ...runs,
  ];
}
