import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { askBox, cardView, runningDetail, stepCount, stepRail, workspaceCaption } from "../src/lib/workspaceCard.ts";
import { WORKSPACES } from "../src/lib/processes.ts";
import type { RunManifest } from "../src/types.ts";

// Expressive UI Orb, slice 3: inside a workspace and the Agent screen (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md).
const src = (f: string) => readFileSync(new URL(`../src/${f}`, import.meta.url), "utf8");
const css = src("index.css");
const hub = src("pages/ProcessHub.tsx");
const page = src("pages/WorkspacePage.tsx");
const agent = src("pages/Agent.tsx");
const T = "2026-11-22T10:00:00Z";
const run = (run_id: string, run_type: string, status: string, extra: Partial<RunManifest> = {}) =>
  ({ run_id, run_type, status, review_count: 0, company_count: 5, completed_count: 5, failed_count: 0, created_at: T, updated_at: T, ...extra }) as unknown as RunManifest;
const R1 = [run("r1", "emerging_themes", "running", { company_count: 480, completed_count: 212 })];
const R2 = [run("r2", "theme", "completed", { review_count: 2 })];
const ws = (id: string) => WORKSPACES.find((w) => w.id === id)!;
const thematic = ws("rdLab").processes.find((p) => p.id === "thematic")!;

test("eo_ac46_caption", () => {
  assert.equal(workspaceCaption(ws("rdLab")), "Workspace · 1 process");
  assert.equal(workspaceCaption(ws("dataHub")), "Workspace · 1 process");
});

test("eo_ac48_status_line", () => {
  const v = cardView(ws("rdLab"), R1, null, new Date(T));
  assert.equal(v.status.word, "Running");
  assert.equal(runningDetail(ws("rdLab"), R1, null, true), "Build a thematic universe · Spot · step 1 of 5");
  assert.equal(runningDetail(ws("rdLab"), R1, null), "Spot · step 1 of 5"); // the start card keeps its detail
  // app-layout-linear slice 4: the status line is the head pill of the workspace page (AC-46, AC-48)
  assert.match(page, /pill=\{itemsQuery\.data \? headPill\(items\.length, stepsRunning\) : undefined\}/);
});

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
  assert.deepEqual(askBox(ws("rdLab"), true), { label: "Ask about Theme Lab" });
  assert.deepEqual(askBox(ws("transitionIntel"), true), { label: "Ask about Design Studio" });
  assert.equal(askBox(ws("rdLab"), false), null);
  // Without the ask handler (canAsk false) the overview renders no Ask ARP panel. Final layouts (owner, 2026-11-30): the
  // panel is the pinned chat of Argus Start, beside the process panels, not an Orb card beside the title.
  // app-layout-linear slice 4 (AC-47, AC-51), changed by app-a1b-layout slice 2 (AC-55): the ask box is a head button that opens the Ask drawer
  assert.match(page, /\{canAsk && \(\s*<button type="button" className="wsp-btn wsp-ghost" onClick=\{ask\.show\}/);
  assert.doesNotMatch(page, /PinnedAsk/);
  assert.equal(hub.match(/<Orb place="workspace"/g), null);
  assert.doesNotMatch(hub, /hub-ask/);
});

test("eo_ac56_sends_trimmed", () => {
  assert.match(src("lib/useAskChat.ts"), /const q = question\.trim\(\);\s*if \(!q \|\| asking !== null \|\| !canAsk\) return false;/);
  assert.match(src("App.tsx"), /<WorkspacePage key=\{active\} id=\{active\} canAsk=\{canAsk\} \/>/);
});

test("eo_ac57_58_agent_orb", () => {
  // spec orb-drawn, slice 2: the title carries the agent mark, not the live Orb
  assert.match(agent, /className="agent-head"[^>]*?icon=\{<AgentMark size=\{56\} named working=\{asking !== null\} \/>\}/s);
  assert.doesNotMatch(agent, /<Orb /);
  assert.doesNotMatch(css, /\.agent-head > \.orb/);
});

test("eo_panels_and_figure", () => {
  assert.match(hub, /<section className="hub-process" data-state=\{state \?\? "unknown"\}/);
  // flat-panes: the panel is a section with a top hairline; no frame and no glow (state shows in the rail and the status text)
  assert.match(css, /\.hub-process \{ padding: 20px 0 22px; border-top: 1px solid var\(--arp-line\);/);
  assert.doesNotMatch(css, /\.hub-process\[data-state=/);
  // the workspace page draws it in the shared head (WorkspaceHead), left of the title
  assert.match(src("components/WorkspaceHead.tsx"), /<WorkspaceDrawing id=\{id\} accent=\{accent\} known=\{known\} fit \/>/);
  assert.match(css, /\.hub-rail \[data-seg="planned"\] \{[^}]*dashed/);
});
