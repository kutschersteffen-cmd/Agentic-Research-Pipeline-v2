// spec rd-lab-stepper, slice 1: the step model (AC-1 to AC-10).
import { test } from "node:test";
import assert from "node:assert/strict";
import { taxonomySteps, type StepsInput } from "../src/lib/taxonomySteps.ts";
import type { Taxonomy } from "../src/types.ts";

const V = (version: number, status: "draft" | "ratified", acts: number) =>
  ({
    taxonomy_id: "t", name: "T", version, status,
    ratified_by: status === "ratified" ? "a" : null, ratified_at: status === "ratified" ? "2026-12-01T10:00:00Z" : null,
    theme: { activities: Array.from({ length: acts }, (_, i) => ({ activity_id: `a${i}` })) },
  }) as unknown as Taxonomy;
const graph = (nodes: string[], edges: string[] = [], entries?: string[]) => ({
  nodes: nodes.map((status) => ({ status })), edges: edges.map((status) => ({ status })), entries: entries?.map((status) => ({ status })),
});
const run = (input: Partial<StepsInput> & { versions: Taxonomy[] }) => taxonomySteps({ graph: null, schema: undefined, ...input });
const lines = (r: ReturnType<typeof run>) => r.steps.map((s) => s.line);
const states = (r: ReturnType<typeof run>) => r.steps.map((s) => s.state);

test("AC-1: a draft with no graph", () => {
  const r = run({ versions: [V(1, "draft", 2)] });
  assert.deepEqual(lines(r), ["2 activities · v1 draft", "No graph yet", "Ready to ratify", "After ratifying"]);
  assert.deepEqual(states(r), ["done", "open", "open", "locked"]);
  assert.equal(r.current, "graph");
});

test("AC-2: open proposals lock the ratify step", () => {
  const r = run({ versions: [V(1, "draft", 1)], graph: graph(["approved", "approved", "proposed"], ["proposed"], []) });
  assert.deepEqual(lines(r).slice(0, 3), ["1 activity · v1 draft", "3 nodes · 2 open", "Waiting for step 2"]);
  assert.deepEqual(states(r).slice(1, 3), ["open", "locked"]);
  assert.equal(r.current, "graph");
});

test("AC-3: a decided graph leaves ratify open", () => {
  const r = run({ versions: [V(1, "draft", 2)], graph: graph(["approved", "rejected"]) });
  assert.deepEqual(lines(r).slice(1, 3), ["2 nodes · 0 open", "Ready to ratify"]);
  assert.deepEqual(states(r).slice(1, 3), ["done", "open"]);
  assert.equal(r.current, "ratify");
});

test("AC-4 to AC-6: a ratified version without, with and with a released schema", () => {
  const base = { versions: [V(1, "ratified", 2)] };
  const none = run({ ...base, schema: null });
  assert.deepEqual(lines(none).slice(1), ["No graph", "Ratified by a on 2026-12-01", "v1 · Not generated"]);
  assert.deepEqual(states(none), ["done", "done", "done", "open"]);
  assert.equal(none.current, "schema");
  assert.equal(lines(run({ ...base, schema: { release_flag: false } }))[3], "v1 · Not released");
  const released = run({ ...base, schema: { release_flag: true } });
  assert.equal(lines(released)[3], "v1 · Released");
  assert.deepEqual(states(released), ["done", "done", "done", "done"]);
  assert.equal(released.current, "schema");
});

test("AC-7: a newer draft over a ratified version, in any input order", () => {
  const r = run({ versions: [V(2, "draft", 3), V(1, "ratified", 2)], schema: { release_flag: true } });
  assert.deepEqual(lines(r), ["3 activities · v2 draft", "No graph yet", "Ready to ratify", "v1 · Released"]);
  assert.deepEqual(states(r), ["done", "open", "open", "done"]);
  assert.equal(r.current, "graph");
});

test("AC-8: a schema that is not loaded yet", () => {
  const r = run({ versions: [V(1, "ratified", 2)] });
  assert.deepEqual({ line: (r.steps[3]).line, state: (r.steps[3]).state }, { line: "v1 · …", state: "open" });
});

test("AC-9: no activities", () => {
  const r = run({ versions: [V(1, "draft", 0)] });
  assert.deepEqual({ line: (r.steps[0]).line, state: (r.steps[0]).state }, { line: "0 activities · v1 draft", state: "open" });
  assert.equal(r.current, "activities");
});

test("AC-10: a proposed entry counts as open", () => {
  const r = run({ versions: [V(1, "draft", 1)], graph: graph(["approved"], [], ["proposed"]) });
  assert.match(r.steps[1].line, /· 1 open$/);
  assert.equal(r.steps[1].state, "open");
});
