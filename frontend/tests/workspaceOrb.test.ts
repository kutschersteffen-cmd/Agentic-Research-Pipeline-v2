import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Expressive UI Orb, slice 3: inside a workspace and the Agent screen (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md).
const src = (f: string) => readFileSync(new URL(`../src/${f}`, import.meta.url), "utf8");
const css = src("index.css");
const agent = src("pages/Agent.tsx");

test("eo_ac56_sends_trimmed", () => {
  assert.match(src("lib/useAskChat.ts"), /const q = question\.trim\(\);\s*if \(!q \|\| asking !== null \|\| !canAsk\) return false;/);
});

test("eo_ac57_58_agent_orb", () => {
  // the head holds its title only (Steffen 2026-12-22): neither the agent mark nor the live Orb
  assert.match(agent, /<ScreenHead title=\{title\}/);
  assert.doesNotMatch(agent, /<AgentMark /);
  assert.doesNotMatch(agent, /<Orb /);
  assert.doesNotMatch(css, /\.agent-head > \.orb/);
});
