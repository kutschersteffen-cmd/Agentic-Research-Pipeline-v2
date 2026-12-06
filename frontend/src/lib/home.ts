import type { ReviewItem, RunManifest } from "../types";
import { WORKSPACES, type Workspace, type WorkspaceId } from "./processes";
import { SIDEBAR_ORDER } from "./sidebar";
import { ITEM_KIND_LABEL, flaggedReasons } from "./reviewKeys";

// What the Home page's "Needs you first" list shows: which workspace an item belongs to, its chip, value and date.

const HOME_ROWS = 8;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The workspaces in the order of the sidebar: Argus, R&D Lab, StewardIQ, Transition Intel, Data Hub. */
export const ORDERED_WORKSPACES: Workspace[] = SIDEBAR_ORDER.map((id) => WORKSPACES.find((w) => w.id === id)!);

/** The workspace whose run types include the item's run type. */
export const workspaceOfItem = (item: ReviewItem): Workspace | undefined => WORKSPACES.find((w) => w.runTypes.includes(item.run_type));

/** Open items per workspace, in the sidebar order. */
export const openCounts = (items: ReviewItem[]): Record<WorkspaceId, number> =>
  Object.fromEntries(ORDERED_WORKSPACES.map((w) => [w.id, items.filter((i) => w.runTypes.includes(i.run_type)).length])) as Record<WorkspaceId, number>;

/** The filter pills after "All": the workspaces with open items, by count descending (ties keep the sidebar order). */
export const pillWorkspaces = (items: ReviewItem[]): Workspace[] => {
  const counts = openCounts(items);
  return ORDERED_WORKSPACES.filter((w) => counts[w.id] > 0).sort((a, b) => counts[b.id] - counts[a.id]);
};

/** `d MMM` of an ISO time (UTC), "—" when there is none. */
export function shortDate(iso: string | undefined): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}` : "—";
}

/** The items to list: those of `workspace` (all when null), oldest run first, then by item key; the list is cut at `HOME_ROWS`. */
export function homeRows(items: ReviewItem[], runs: RunManifest[], workspace: WorkspaceId | null): { rows: ReviewItem[]; total: number } {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const mine = items.filter((i) => !workspace || workspaceOfItem(i)?.id === workspace);
  // An item whose run is unknown has no date: it goes last.
  const when = (i: ReviewItem) => created.get(i.run_id) ?? "~";
  const sorted = [...mine].sort((a, b) => (when(a) < when(b) ? -1 : when(a) > when(b) ? 1 : a.item_key < b.item_key ? -1 : a.item_key > b.item_key ? 1 : 0));
  return { rows: sorted.slice(0, HOME_ROWS), total: mine.length };
}

/** The chip: the first reason the item was flagged for, else its kind. */
export function itemChip(item: ReviewItem): string {
  const reason = flaggedReasons(item.payload)[0]?.replaceAll("_", " ");
  return reason ? reason.charAt(0).toUpperCase() + reason.slice(1) : ITEM_KIND_LABEL[item.kind];
}

/** The item's value as text, "—" when its payload has none. */
export function itemValue(item: ReviewItem): string {
  const value = (item.payload.field as { value?: unknown } | undefined)?.value;
  return value === null || value === undefined || typeof value === "object" ? "—" : String(value);
}
