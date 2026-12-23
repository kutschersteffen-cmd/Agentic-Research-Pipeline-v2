import test from "node:test";
import assert from "node:assert/strict";
import { workspaceOfRoute } from "../src/lib/processes.ts";

// App-wide top bar, PR 1 (docs/superpowers/specs/2026-11-15-app-wide-top-bar-design.md).
test("pr1_ac10_workspace_of_route", () => {
  const cases: [string, string | null][] = [
    ["#/argus", "argus"], ["#/argus/abc123", "argus"], ["#/argus/new", "argus"],
    ["#/argus/new/transition_plan", "transitionIntel"], ["#/engagements", "stewardiq"], ["#/library", "dataHub"],
    ["#/review", null], ["#/reporting", null], ["#/home", null], ["#/nosuch", null],
    ["#/review/extraction/x", null],
    ["#/themes", "rdLab"], ["#/themes/d1", "rdLab"], ["#/designStrategy", "rdLab"], ["#/taxonomy/theme/t1", "rdLab"], // unlisted pages keep their workspace (spec rd-lab-stepper D3)
  ];
  for (const [h, want] of cases) assert.equal(workspaceOfRoute(h), want, h);
});

test("the Research Desk (#/argus/desk) belongs to R&D Lab, not Argus", () => {
  assert.equal(workspaceOfRoute("#/argus/desk"), "rdLab");
  assert.equal(workspaceOfRoute("#/argus/desk/chat1"), "rdLab");
  assert.equal(workspaceOfRoute("#/argus/new"), "argus");
});
