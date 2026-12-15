// The StewardIQ cockpit's rules (spec research-workbench, slice 7, AC-58).
import test from "node:test";
import assert from "node:assert/strict";
import { inWindow, pipeline, statistics, upcomingEngagements, votingThisYear, windowOf } from "../src/lib/stewardCockpit.ts";

const issue = (over: Record<string, unknown> = {}) => ({
  issue_id: "i1", theme: "board_governance", status: "open", opened_at: "2026-12-01", milestone_stage: "contacted", commitments: [], objectives: [], correspondence: [], milestone_history: [], ...over,
});
const record = (name: string, issues: unknown[], sector: string | null = null) => ({ company_id: name, name, sector, contacts: [], issues, created_at: "x", updated_at: "x" });
const asRecords = (r: unknown[]) => r as never;

test("the window runs from today to today + 30 days, both included", () => {
  const w = windowOf(new Date(2026, 11, 14, 21, 0));
  assert.deepEqual(w, { from: "2026-12-14", to: "2027-01-13" });
  assert.ok(inWindow("2026-12-14T00:00:00Z", w) && inWindow("2027-01-13", w));
  assert.ok(!inWindow("2026-12-13", w) && !inWindow("2027-01-14", w) && !inWindow(null, w));
});

test("an open issue is upcoming by its earliest open commitment or objective due in the window", () => {
  const w = { from: "2026-12-14", to: "2027-01-13" };
  const rows = upcomingEngagements(asRecords([
    record("Alpha", [issue({ commitments: [{ text: "Publish a target", status: "open", target_date: "2027-01-05" }, { text: "Later", status: "open", target_date: "2027-03-01" }] })]),
    record("Beta", [issue({ issue_id: "i2", objectives: [{ description: "Board refresh", status: "open", target_date: "2026-12-20" }] })]),
    record("Gamma", [issue({ issue_id: "i3", commitments: [{ text: "Done", status: "verified", target_date: "2026-12-20" }] })]),
    record("Delta", [issue({ issue_id: "i4", status: "resolved", commitments: [{ text: "x", status: "open", target_date: "2026-12-20" }] })]),
  ]), w);
  assert.deepEqual(rows.map((r) => [r.company, r.action, r.due]), [["Beta", "Board refresh", "2026-12-20"], ["Alpha", "Publish a target", "2027-01-05"]]);
});

test("statistics count open engagements and votes against per region, sector or topic; a topic has no votes column", () => {
  const records = asRecords([record("Alpha", [issue(), issue({ issue_id: "i2", theme: "coal_exit" })]), record("Beta", [issue({ issue_id: "i3" })])]);
  const where = (_id: string | null | undefined, name: string | null | undefined) => (name === "Alpha" ? { sector: "Utilities", country: "DE" } : { sector: "Energy", country: "DE" });
  const meetings = [{ company_name: "Alpha", against_items: 2 }, { company_name: "Beta", against_items: 1 }];
  assert.deepEqual(statistics("Region", records, where, meetings), [{ group: "DE", engagements: 3, against: 3 }]);
  assert.deepEqual(statistics("Sector", records, where, meetings), [{ group: "Utilities", engagements: 2, against: 2 }, { group: "Energy", engagements: 1, against: 1 }]);
  assert.deepEqual(statistics("Topic", records, where, meetings), [{ group: "board governance", engagements: 2, against: null }, { group: "coal exit", engagements: 1, against: null }]);
});

test("the pipeline counts open issues per milestone stage in order", () => {
  const counts = pipeline([issue(), issue({ milestone_stage: "contacted" }), issue({ milestone_stage: "commitment_made" })] as never);
  assert.deepEqual(counts.map((c) => c.count), [0, 2, 0, 0, 1, 0]);
  assert.equal(counts[0].label, "Identified");
});

test("this year's votes are the final directions of the meetings dated this year", () => {
  const rec = (d: string) => ({ recommendation: { final_direction: d } });
  const t = votingThisYear([
    { meeting_date: "2026-05-14T00:00:00Z", items: [rec("for"), rec("against"), rec("abstain"), rec("withhold"), { recommendation: null }] },
    { meeting_date: "2025-05-14T00:00:00Z", items: [rec("for")] },
    { meeting_date: null, items: [rec("for")] },
  ], 2026);
  assert.deepEqual(t, { for: 1, against: 2, abstain: 1 });
});
