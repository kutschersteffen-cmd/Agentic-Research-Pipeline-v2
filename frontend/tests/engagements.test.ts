// Engagements (spec stewardiq-stewardos, slice 7): the rules behind the page.
import test from "node:test";
import assert from "node:assert/strict";
import { mergeUniverses, openIssues } from "../src/lib/engagements.ts";
import { WORKSPACES } from "../src/lib/processes.ts";

const issue = (id: string, status: string, opened_at: string, extra: object = {}) =>
  ({ issue_id: id, theme: `t_${id}`, status, opened_at, milestone_stage: "identified", escalation_stage: "private_engagement", milestone_history: [], correspondence: [], ...extra }) as never;
const record = (name: string, issues: unknown[]) => ({ company_id: name, name, issues }) as never;

test("open issues are the open and stalled ones, newest opened first (AC-86)", () => {
  const rows = openIssues([record("A", [issue("1", "open", "2026-01-02"), issue("2", "resolved", "2026-05-01")]), record("B", [issue("3", "stalled", "2026-03-01")])]);
  assert.deepEqual(rows.map((r) => r.issue.issue_id), ["3", "1"]);
});

const programme = (name: string, members: [string, string, "proposed" | "confirmed" | "ended"][]) =>
  ({ name, members: members.map(([issuer_id, company, status]) => ({ issuer_id, company, status })) }) as never;

test("the merged set is the union or the intersection of the ticked universes (AC-91)", () => {
  const p1 = programme("P1", [["a", "Alpha", "confirmed"], ["b", "Beta", "confirmed"], ["z", "Gone", "ended"]]);
  const p2 = programme("P2", [["b", "Beta", "proposed"], ["c", "Gamma", "confirmed"]]);
  assert.deepEqual(mergeUniverses([p1, p2], "union").map((r) => [r.company, r.universes, r.status]), [
    ["Alpha", "P1", "confirmed"], ["Beta", "P1, P2", "proposed"], ["Gamma", "P2", "confirmed"],
  ]);
  assert.deepEqual(mergeUniverses([p1, p2], "intersection").map((r) => r.issuer_id), ["b"]);
});

test("no step of a workspace opens the Priority worklist any more (AC-94)", () => {
  const steps = WORKSPACES.flatMap((w) => w.processes.flatMap((p) => p.steps));
  assert.ok(!steps.some((s) => s.tab === "stewardship" && s.sub === "workbench"));
  assert.ok(steps.some((s) => s.tab === "engagements" && s.label === "StewardIQ · Engagements"));
});
