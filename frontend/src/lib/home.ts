import type { ReviewItem, RunManifest } from "../types";
import { WORKSPACES, type Workspace, type WorkspaceId } from "./processes";
import { SIDEBAR_ORDER } from "./sidebar";
import { valueLabel } from "./fieldValue";
import { ITEM_KIND_LABEL, flaggedReasons } from "./reviewKeys";
import { ACTIVE_STATUSES } from "./runs";

// What the Home page's "Needs you first" list shows: which workspace an item belongs to, its chip, value and date.

const HOME_ROWS = 8;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The workspaces in the order of the sidebar: Argus, R&D Lab, StewardIQ, Transition Intel, Data Hub. */
export const ORDERED_WORKSPACES: Workspace[] = SIDEBAR_ORDER.map((id) => WORKSPACES.find((w) => w.id === id)!);

/** The workspace whose run types include the item's run type; Argus View for the others (identity, discovery), where their steps live. */
export const workspaceOfItem = (item: ReviewItem): Workspace => WORKSPACES.find((w) => w.runTypes.includes(item.run_type)) ?? WORKSPACES.find((w) => w.id === "argus")!;

/** Open items per workspace, in the sidebar order. */
export const openCounts = (items: ReviewItem[]): Record<WorkspaceId, number> =>
  Object.fromEntries(ORDERED_WORKSPACES.map((w) => [w.id, items.filter((i) => workspaceOfItem(i).id === w.id).length])) as Record<WorkspaceId, number>;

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

const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/** The items to list: those of `workspace` (all when null), oldest run first, then by item key; the list is cut at `HOME_ROWS`.
 * `dateOf` gives a row's run date as `d MMM`. */
export function homeRows(items: ReviewItem[], runs: RunManifest[], workspace: WorkspaceId | null): { rows: ReviewItem[]; total: number; dateOf: (i: ReviewItem) => string } {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const mine = items.filter((i) => !workspace || workspaceOfItem(i).id === workspace);
  // An item whose run is unknown has no date: it goes last.
  const when = (i: ReviewItem) => created.get(i.run_id) ?? "~";
  const sorted = [...mine].sort((a, b) => compare(when(a), when(b)) || compare(a.item_key, b.item_key));
  return { rows: sorted.slice(0, HOME_ROWS), total: mine.length, dateOf: (i) => shortDate(created.get(i.run_id)) };
}

/** The chip: the first reason the item was flagged for (not a `check:` code), else its kind. */
export function itemChip(item: ReviewItem): string {
  const reason = flaggedReasons(item.payload).find((r) => !r.startsWith("check:"))?.replaceAll("_", " ");
  return reason ? reason.charAt(0).toUpperCase() + reason.slice(1) : ITEM_KIND_LABEL[item.kind];
}

/** The item's value as the Argus lists show it (with its unit), "—" when its payload has none. */
export function itemValue(item: ReviewItem): string {
  const field = item.payload.field as Parameters<typeof valueLabel>[0] | undefined;
  return field && field.value != null ? valueLabel({ value: field.value, value_state: field.value_state, unit: field.unit ?? null }) : "—";
}

const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** `2 December`, in local time: where the head's sentence says since when the oldest item waits. */
const dayLongMonth = (iso: string): string => {
  const d = new Date(iso);
  return `${d.getDate()} ${LONG_MONTHS[d.getMonth()]}`;
};

/** The head's sentence under the headline: the oldest open item's date and workspace, then how many agents run.
 * Each half is left out when unknown. `asking`: a question out in the Ask drawer counts as one agent, as in the status line. */
export function homeSentence(items: ReviewItem[], runs: RunManifest[] | null, asking = false): string {
  const oldest = homeRows(items, runs ?? [], null).rows[0];
  const created = oldest && runs?.find((r) => r.run_id === oldest.run_id)?.created_at;
  const since = created ? `The oldest since ${dayLongMonth(created)}, in ${workspaceOfItem(oldest).name}. ` : "";
  const k = runs ? runs.filter((r) => ACTIVE_STATUSES.has(r.status)).length + (asking ? 1 : 0) : null;
  const agents = k === null ? "" : k === 0 ? "No agent running." : `${k} ${k === 1 ? "agent" : "agents"} running.`;
  return (since + agents).trim();
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** The head's crumb, in local time: `Saturday 12 December`. */
export const crumbDate = (d: Date): string => `${WEEKDAYS[d.getDay()]} ${d.getDate()} ${LONG_MONTHS[d.getMonth()]}`;
