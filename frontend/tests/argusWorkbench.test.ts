// The Argus list panes and run steps (spec research-workbench, slice 5).
import assert from "node:assert/strict";
import test from "node:test";
import { listOf } from "../src/lib/workbench.ts";
import { runSteps, stageSteps } from "../src/lib/runSteps.ts";

test("listOf: workspaces open their dedicated Left Panel; Home and Inbox stay 2-pane", () => {
  assert.deepEqual(listOf("argus", "#/argus"), { root: "#/argus", workspace: "argus", name: "Argus View", kind: "runs" });
  for (const h of ["#/argus/new", "#/argus/F1/3"]) {
    assert.deepEqual(listOf("argus", h), { root: "#/argus", workspace: "argus", name: "Argus View", kind: "flow" }, h);
  }
  for (const h of ["#/argus/run/rA", "#/argus/runs", "#/argus/inspector/rA", "#/argus/review", "#/argus/desk", "#/argus/glasbox", "#/argus/docs", "#/backgroundAgents"]) {
    assert.deepEqual(listOf("argus", h), { root: "#/argus", workspace: "argus", name: "Argus View", kind: "links" }, h);
  }
  assert.deepEqual(listOf("rdLab", "#/rdLab"), { root: "#/rdLab", workspace: "rdLab", name: "Theme Lab", kind: "links" });
  assert.deepEqual(listOf("stewardiq", "#/stewardiq"), { root: "#/stewardiq", workspace: "stewardiq", name: "StewardIQ", kind: "links" });
  assert.deepEqual(listOf("portfolios", "#/portfolios"), { root: "#/portfolios", workspace: null });
  assert.deepEqual(listOf("companies", "#/companies"), { root: "#/companies", workspace: null });
  assert.deepEqual(listOf("agent", "#/agent"), { root: "#/agent", workspace: null, name: "Notes & reports" });
  assert.equal(listOf("home", "#/home"), null);
  assert.equal(listOf("inbox", "#/inbox"), null);
  assert.equal(listOf(null, "#/whatif"), null);
});

test("runSteps: Queued, Running, Review, Done from the manifest", () => {
  const states = (status: string, review_count = 0) => runSteps({ status, review_count } as never).map((s) => s.state);
  assert.deepEqual(states("pending"), ["now", "wait", "wait", "wait"]);
  assert.deepEqual(states("running"), ["done", "now", "wait", "wait"]);
  assert.deepEqual(states("completed", 2), ["done", "done", "now", "wait"]);
  assert.deepEqual(states("completed"), ["done", "done", "done", "done"]);
  assert.deepEqual(runSteps({ status: "running", review_count: 0 } as never).map((s) => s.label), ["Queued", "Running", "Review", "Done"]);
  // a run that stopped is not "Running" in the list pane
  assert.equal(runSteps({ status: "failed", review_count: 0 } as never)[1].label, "Failed");
  assert.equal(runSteps({ status: "cancelled", review_count: 0 } as never)[1].label, "Stopped");
});

test("stageSteps: a stage is done when every company is past it, now while one works in it", () => {
  const company = (stages: Record<string, string>) => ({ company_id: "c", name: "C", percent: 0, stages: Object.fromEntries(Object.entries(stages).map(([k, status]) => [k, { status }])) });
  const steps = stageSteps([company({ read: "done", find: "running" }), company({ read: "done", find: "done" })] as never);
  assert.deepEqual(steps.map((s) => s.state), ["done", "now", "wait", "wait", "wait"]);
  assert.deepEqual(steps.map((s) => s.label), ["Read", "Find", "Extract", "Check", "Combine"]);
});
