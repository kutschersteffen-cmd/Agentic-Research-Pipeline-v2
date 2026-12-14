// Engagements (spec stewardiq-stewardos, slice 7): the rules behind the page.
import test from "node:test";
import assert from "node:assert/strict";
import { closedIssues, closedMonth, engageNext, issueLine, lastContact, mergeUniverses, nextMeeting, openIssues, recentCalls } from "../src/lib/engagements.ts";
import { WORKSPACES } from "../src/lib/processes.ts";

const issue = (id: string, status: string, opened_at: string, extra: object = {}) =>
  ({ issue_id: id, theme: `t_${id}`, status, opened_at, milestone_stage: "identified", escalation_stage: "private_engagement", milestone_history: [], correspondence: [], ...extra }) as never;
const record = (name: string, issues: unknown[]) => ({ company_id: name, name, issues }) as never;

test("open issues are the open and stalled ones, newest opened first (AC-86)", () => {
  const rows = openIssues([record("A", [issue("1", "open", "2026-01-02"), issue("2", "resolved", "2026-05-01")]), record("B", [issue("3", "stalled", "2026-03-01")])]);
  assert.deepEqual(rows.map((r) => r.issue.issue_id), ["3", "1"]);
  assert.equal(issueLine(rows[1].issue), "identified · private engagement · opened 2 Jan 2026");
});

test("the last contact is the newest correspondence entry (AC-89b)", () => {
  assert.equal(lastContact(issue("1", "open", "2026-01-01")), null);
  const i = issue("1", "open", "2026-01-01", { correspondence: [{ date: "2026-02-03" }, { date: "2026-03-04T10:00:00+00:00" }] });
  assert.equal(lastContact(i), "last contact 4 Mar 2026");
});

test("post-call documentation lists the ten newest entries with who logged them (AC-89b)", () => {
  const entries = Array.from({ length: 12 }, (_, n) => ({ entry_id: `e${n}`, date: `2026-01-${String(n + 1).padStart(2, "0")}`, type: "letter", summary: `s${n}`, logged_by: n === 11 ? "analyst1" : null }));
  const calls = recentCalls([record("Test Corp", [issue("1", "open", "2026-01-01", { correspondence: entries })])]);
  assert.equal(calls.length, 10);
  assert.deepEqual(calls[0], { key: "e11", day: "12 Jan", head: "Test Corp · letter", summary: "s11", loggedBy: "analyst1" });
  assert.equal(calls[9].key, "e2");
});

test("closed objectives show the month of the last milestone change, else of opening (AC-89c)", () => {
  const rows = closedIssues([record("A", [
    issue("1", "resolved", "2026-01-05", { milestone_history: [{ changed_at: "2026-03-09T00:00:00+00:00" }] }),
    issue("2", "closed", "2026-04-01"),
    issue("3", "open", "2026-05-01"),
  ])]);
  assert.deepEqual(rows.map((r) => [r.issue.issue_id, closedMonth(r)]), [["2", "Apr 2026"], ["1", "Mar 2026"]]);
});

const row = (id: string, score: number, open: number, next: { days: number } | null = null) => ({ issuer_id: id, score, open_engagements: open, next_meeting: next }) as never;

test("who to engage next: no open engagement, by score, at most ten (AC-88)", () => {
  const rows = [row("a", 1, 0), row("b", 9, 1), ...Array.from({ length: 11 }, (_, n) => row(`c${n}`, 2 + n / 10, 0))];
  const next = engageNext({ rows } as never);
  assert.equal(next.length, 10);
  assert.equal(next[0].issuer_id, "c10");
  assert.ok(next.every((r) => r.open_engagements === 0));
  assert.ok(next.every((r, i) => i === 0 || next[i - 1].score >= r.score));
});

test("the next meeting is the worklist date plus the days, or a dash", () => {
  assert.equal(nextMeeting("2026-12-13", { days: 20 } as never), "2 Jan 2027");
  assert.equal(nextMeeting("2026-12-13", null), "–");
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
