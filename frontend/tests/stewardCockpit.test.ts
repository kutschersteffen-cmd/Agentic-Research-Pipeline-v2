// The StewardIQ cockpit's rules (spec research-workbench, slice 7, AC-58).
import test from "node:test";
import assert from "node:assert/strict";
import { inWindow, pipeline, statistics, upcomingEngagements, windowOf } from "../src/lib/stewardCockpit.ts";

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
  const byCountry = [{ key: "US", against_management: 7 }, { key: "DE", against_management: 3 }, { key: "CH", against_management: 8 }, { key: "Switzerland", against_management: 1 }, { key: "NL", against_management: 0 }];
  assert.deepEqual(statistics("Region", records, where, byCountry), [{ group: "Germany", engagements: 3, against: 3 }, { group: "Switzerland", engagements: 0, against: 9 }, { group: "United States", engagements: 0, against: 7 }]);
  assert.deepEqual(statistics("Sector", records, where, [{ key: "Energy", against_management: 1 }, { key: "Utilities", against_management: 2 }]), [{ group: "Utilities", engagements: 2, against: 2 }, { group: "Energy", engagements: 1, against: 1 }]);
  assert.deepEqual(statistics("Topic", records, where, []), [{ group: "board governance", engagements: 2, against: null }, { group: "coal exit", engagements: 1, against: null }]);
});

test("the pipeline counts open issues per milestone stage in order", () => {
  const counts = pipeline([issue(), issue({ milestone_stage: "contacted" }), issue({ milestone_stage: "commitment_made" })] as never);
  assert.deepEqual(counts.map((c) => c.count), [0, 2, 0, 0, 1, 0]);
  assert.equal(counts[0].label, "Identified");
});
