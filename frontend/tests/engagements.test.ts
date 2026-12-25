// Engagements (spec stewardiq-stewardos, slice 7): the rules behind the page.
import test from "node:test";
import assert from "node:assert/strict";
import { WORKSPACES } from "../src/lib/processes.ts";

test("no step of a workspace opens the Priority worklist any more (AC-94)", () => {
  const steps = WORKSPACES.flatMap((w) => w.processes.flatMap((p) => p.steps));
  assert.ok(!steps.some((s) => s.tab === "stewardship" && s.sub === "workbench"));
  assert.ok(steps.some((s) => s.tab === "engagements" && s.label === "StewardIQ · Engagements"));
});
