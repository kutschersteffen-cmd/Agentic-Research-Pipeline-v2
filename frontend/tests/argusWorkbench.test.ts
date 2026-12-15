// The Argus list panes and run steps (spec research-workbench, slice 5).
import assert from "node:assert/strict";
import test from "node:test";
import { listOf } from "../src/lib/workbench.ts";
import { runSteps, stageSteps } from "../src/lib/runSteps.ts";

test("listOf: every Argus page lists the same screens, only a flow being set up shows its steps", () => {
  assert.equal(listOf("argus", "#/argus")?.kind, "links");
  assert.equal(listOf("argus", "#/argus/new")?.kind, "flow");
  assert.equal(listOf("argus", "#/argus/F1/3")?.kind, "flow");
  for (const h of ["#/argus/run/rA", "#/argus/runs", "#/argus/inspector/rA", "#/argus/review"]) assert.equal(listOf("argus", h)?.kind, "links", h);
  assert.equal(listOf("argus", "#/argus/desk")?.kind, "links");
  assert.equal(listOf("argus", "#/backgroundAgents")?.kind, "links");
  assert.equal(listOf("rdLab", "#/rdLab")?.kind, "links");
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
