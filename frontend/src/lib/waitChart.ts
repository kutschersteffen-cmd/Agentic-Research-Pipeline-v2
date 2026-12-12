import type { ReviewItem, RunManifest } from "../types";
import { ORDERED_WORKSPACES, workspaceOfItem } from "./home";
import type { Workspace } from "./processes";
import { ACTIVE_STATUSES, decisionRunType } from "./runs";

// What the wait chart shows (spec app-a1b-layout, slice 3): seven local days, and per workspace the open review items on
// the day their run started plus the runs working now. Pure functions of the items and runs.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const DAYS = 7;
/** Marks one cell shows before `+n`. */
const CELL_MARKS = 3;

/** `d MMM` of a local date. */
export const dayLabel = (d: Date): string => `${d.getDate()} ${MONTHS[d.getMonth()]}`;

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

/** The seven days, six days ago first, today last. */
export function chartDays(now: Date): Date[] {
  const today = startOfDay(now);
  return Array.from({ length: DAYS }, (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - (DAYS - 1 - i)));
}

/** The column of a time: the first one holds everything older (and what has no time), the last one what is later. */
export function columnOf(iso: string | undefined, days: Date[]): number {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return 0;
  const at = days.findLastIndex((d) => d.getTime() <= t.getTime());
  return Math.max(at, 0);
}

type Mark = { item: ReviewItem; since: string | null; column: number };
export type Lane = { workspace: Workspace; open: number; cells: { marks: Mark[]; more: number }[]; running: RunManifest[] };

const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/** One lane per workspace in sidebar order. A cell shows its three oldest marks; `more` counts the rest. */
export function waitLanes(items: ReviewItem[], runs: RunManifest[] | null, days: Date[]): Lane[] {
  const created = new Map((runs ?? []).map((r) => [r.run_id, r.created_at]));
  const running = (runs ?? []).filter((r) => ACTIVE_STATUSES.has(r.status)).sort((a, b) => compare(b.created_at, a.created_at));
  return ORDERED_WORKSPACES.map((workspace) => {
    const mine = items.filter((i) => workspaceOfItem(i).id === workspace.id);
    const marks = mine
      .map((item): Mark => {
        const at = created.get(item.run_id);
        return { item, since: at ? dayLabel(new Date(at)) : null, column: columnOf(at, days) };
      })
      // "~" sorts after every ISO date: an item whose run is unknown goes last.
      .sort((a, b) => compare(created.get(a.item.run_id) ?? "~", created.get(b.item.run_id) ?? "~") || compare(a.item.item_key, b.item.item_key));
    const cells = days.map((_, column) => {
      const here = marks.filter((m) => m.column === column);
      return { marks: here.slice(0, CELL_MARKS), more: Math.max(here.length - CELL_MARKS, 0) };
    });
    return { workspace, open: mine.length, cells, running: running.filter((r) => workspace.runTypes.includes(decisionRunType(r))) };
  });
}

/** Where a mark goes outside Home: the Argus review for extraction and transition-plan runs, else the review of its run. */
export function markHref(item: ReviewItem): string {
  const run = encodeURIComponent(item.run_id);
  return item.run_type === "extraction" || item.run_type === "transition_plan"
    ? `#/argus/review/${run}/${encodeURIComponent(item.item_key)}`
    : `#/review/${encodeURIComponent(item.run_type)}/${run}`;
}
