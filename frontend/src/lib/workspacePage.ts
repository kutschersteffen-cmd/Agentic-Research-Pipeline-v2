import { ACTIVE_STATUSES } from "./runs";
import type { Workspace } from "./processes";
import { DONE } from "./workspaceCard";
import type { ReviewItem, RunManifest } from "../types";

// What a workspace page (spec app-layout-linear, slice 4) counts and lists, from the runs and review items of its run types.

const runsOf = (w: Workspace, runs: RunManifest[]): RunManifest[] => runs.filter((r) => w.runTypes.includes(r.run_type));
export const itemsOf = (w: Workspace, items: ReviewItem[]): ReviewItem[] => items.filter((i) => w.runTypes.includes(i.run_type));

const newestFirst = (a: RunManifest, b: RunManifest) => (a.created_at < b.created_at ? 1 : -1);

/** Items oldest first: by the created date of their run, then by key. */
export function oldestFirst(items: ReviewItem[], runs: RunManifest[]): ReviewItem[] {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const at = (i: ReviewItem) => created.get(i.run_id) ?? "";
  return [...items].sort((a, b) => (at(a) < at(b) ? -1 : at(a) > at(b) ? 1 : a.item_key < b.item_key ? -1 : a.item_key > b.item_key ? 1 : 0));
}

/** The right column's Activity: runs that are running, runs that failed, and the newest one that finished. */
export function workspaceActivity(w: Workspace, runs: RunManifest[]): { running: RunManifest[]; failed: RunManifest[]; finished: RunManifest | null } {
  const mine = runsOf(w, runs).sort(newestFirst);
  return {
    running: mine.filter((r) => ACTIVE_STATUSES.has(r.status)),
    failed: mine.filter((r) => r.status === "failed"),
    finished: mine.find((r) => DONE.has(r.status)) ?? null,
  };
}

/** How far a run is, in whole percent; null when it has no companies to count. */
export const percentDone = (r: RunManifest): number | null => (r.company_count > 0 ? Math.floor((100 * (r.completed_count + r.failed_count)) / r.company_count) : null);

