// What a workspace page counts and lists (spec app-layout-linear, slice 4: AC-48).
import { describe, expect, it } from "vitest";
import { WORKSPACES } from "../src/lib/processes";
import { oldestFirst, percentDone, workspaceActivity } from "../src/lib/workspacePage";
import type { ReviewItem, RunManifest } from "../src/types";

const rdLab = WORKSPACES.find((w) => w.id === "rdLab")!;
const run = (run_id: string, run_type: string, status: string, created_at: string, extra: Partial<RunManifest> = {}) =>
  ({ run_id, run_type, status, created_at, updated_at: created_at, company_count: 0, completed_count: 0, failed_count: 0, review_count: 0, ...extra }) as unknown as RunManifest;
const item = (run_id: string, item_key: string, kind = "value", run_type = "theme") => ({ run_id, item_key, kind, run_type, payload: {}, state: "pending", escalated: false, high_risk: false, decision: null }) as unknown as ReviewItem;

const runs = [
  run("a", "theme", "running", "2026-11-30T10:00:00Z", { company_count: 8, completed_count: 2, failed_count: 1 }),
  run("b", "theme", "completed", "2026-11-05T10:00:00Z"),
  run("c", "theme", "completed", "2026-10-30T10:00:00Z"),
  run("d", "extraction", "running", "2026-11-30T11:00:00Z"),
];
describe("items and activity", () => {
  it("orders items by the created date of their run, then by key", () => {
    expect(oldestFirst([item("a", "z"), item("c", "y"), item("a", "b")], runs).map((i) => `${i.run_id}/${i.item_key}`)).toEqual(["c/y", "a/b", "a/z"]);
  });

  it("groups the activity and counts a run's progress in whole percent", () => {
    const act = workspaceActivity(rdLab, [...runs, run("e", "theme", "failed", "2026-11-29T10:00:00Z")]);
    expect([act.running.map((r) => r.run_id), act.failed.map((r) => r.run_id), act.finished?.run_id]).toEqual([["a"], ["e"], "b"]);
    expect(percentDone(runs[0])).toBe(37);
    expect(percentDone(runs[1])).toBeNull();
  });
});
