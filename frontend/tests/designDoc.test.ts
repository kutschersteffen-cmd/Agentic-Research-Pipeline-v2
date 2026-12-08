import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

// App-wide top bar, PR 1, AC-24, superseded by app-layout-linear (2026-12-06, item 1.3): DESIGN.md describes the
// sidebar and the phone bar, not the top bar and the workspace row.
test("pr1_ac24_design_md", () => {
  const up = ["../../", "../../../", "../../../../"].map((p) => new URL(`${p}DESIGN.md`, import.meta.url));
  const design = readFileSync(up.find((u) => existsSync(u)) ?? up[0], "utf8");
  assert.ok(design.includes("**Sidebar:**"), "Sidebar entry");
  assert.ok(design.includes("**Phone bar:**"), "Phone bar entry");
  assert.ok(!design.includes("**Top bar:**"), "no Top bar entry");
  assert.ok(!design.includes("**Workspace row:**"), "no Workspace row entry");
});

// One waiting count, AC-13: the badge's entry names all three parts.
test("wc_ac13_design_md", () => {
  const up = ["../../", "../../../", "../../../../"].map((p) => new URL(`${p}DESIGN.md`, import.meta.url));
  const design = readFileSync(up.find((u) => existsSync(u)) ?? up[0], "utf8");
  const entry = design.split("\n").find((l) => l.startsWith('- **"Needs you" count:**')) ?? "";
  assert.ok(entry.includes("open review items, open stewardship decisions and undecided ballots"), entry);
});
