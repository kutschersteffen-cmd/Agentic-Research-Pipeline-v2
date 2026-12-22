import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { stepCount, stepRail } from "../src/lib/workspaceCard.ts";
import { WORKSPACES } from "../src/lib/processes.ts";
import type { RunManifest } from "../src/types.ts";

// Expressive UI Orb, slice 3: inside a workspace and the Agent screen (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md).
const src = (f: string) => readFileSync(new URL(`../src/${f}`, import.meta.url), "utf8");
const css = src("index.css");
const hub = src("pages/ProcessHub.tsx");
const agent = src("pages/Agent.tsx");
const T = "2026-11-22T10:00:00Z";
const run = (run_id: string, run_type: string, status: string, extra: Partial<RunManifest> = {}) =>
  ({ run_id, run_type, status, review_count: 0, company_count: 5, completed_count: 5, failed_count: 0, created_at: T, updated_at: T, ...extra }) as unknown as RunManifest;
const R1 = [run("r1", "emerging_themes", "running", { company_count: 480, completed_count: 212 })];
const R2 = [run("r2", "theme", "completed", { review_count: 2 })];
const ws = (id: string) => WORKSPACES.find((w) => w.id === id)!;
const thematic = ws("rdLab").processes.find((p) => p.id === "thematic")!;

test("eo_ac49_51_step_rail", () => {
  assert.deepEqual(stepRail(thematic, R1, null), ["now", "idle", "idle", "idle", "idle"]);
  assert.deepEqual(stepRail(thematic, R2, null), ["idle", "idle", "done", "wait", "idle"]);
  assert.deepEqual(stepRail(thematic, null, null), Array(5).fill("unknown"));
  const planned = { ...thematic, steps: [...thematic.steps.slice(0, 1), { ...thematic.steps[1], planned: true }] };
  assert.deepEqual(stepRail(planned, null, null), ["unknown", "planned"]);
  assert.deepEqual(stepRail(planned, R1, null), ["now", "planned"]);
});

test("eo_ac50_step_count", () => {
  const spot = thematic.steps[0];
  assert.equal(stepCount(spot, R1), "212 of 480");
  assert.equal(stepCount(spot, null), null);
  assert.equal(stepCount(spot, [run("r1", "emerging_themes", "running", { company_count: 0, completed_count: 0 })]), null);
  assert.equal(stepCount(spot, [run("r9", "emerging_themes", "completed", { company_count: 9, completed_count: 9 })]), null);
  // The most recently updated running or pending run counts.
  const newer = run("r1b", "emerging_themes", "pending", { company_count: 10, completed_count: 3, updated_at: "2026-11-22T11:00:00Z" });
  assert.equal(stepCount(spot, [...R1, newer]), "3 of 10");
});

test("eo_ac54_55_ask_box", () => {
  // The panel is the pinned chat of Argus Start, beside the process panels, not an Orb card beside the title.
  assert.equal(hub.match(/<Orb place="workspace"/g), null);
  assert.doesNotMatch(hub, /hub-ask/);
});

test("eo_ac56_sends_trimmed", () => {
  assert.match(src("lib/useAskChat.ts"), /const q = question\.trim\(\);\s*if \(!q \|\| asking !== null \|\| !canAsk\) return false;/);
});

test("eo_ac57_58_agent_orb", () => {
  // the head holds its title only (Steffen 2026-12-22): neither the agent mark nor the live Orb
  assert.match(agent, /className="agent-head"\s*title=\{headTitle\}/);
  assert.doesNotMatch(agent, /<AgentMark /);
  assert.doesNotMatch(agent, /<Orb /);
  assert.doesNotMatch(css, /\.agent-head > \.orb/);
});

test("eo_panels_and_figure", () => {
  assert.match(hub, /<section className="hub-process" data-state=\{state \?\? "unknown"\}/);
  // flat-panes: the panel is a section with a top hairline; no frame and no glow (state shows in the rail and the status text)
  assert.match(css, /\.hub-process \{ padding: 20px 0 22px; border-top: 1px solid var\(--arp-line\);/);
  assert.doesNotMatch(css, /\.hub-process\[data-state=/);
  assert.match(css, /\.hub-rail \[data-seg="planned"\] \{[^}]*dashed/);
});
