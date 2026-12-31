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

// shadcn-look, AC-11: DESIGN.md states the look the app has.
test("sl_ac11_design_md", () => {
  const design = readFileSync(new URL("../../DESIGN.md", import.meta.url), "utf8");
  for (const said of ["10px side padding", "Geist 14px, weight 500", "3px ring", "50% opacity", "**Table:** no outer frame"]) assert.ok(design.includes(said), said);
  for (const gone of ["dips to 97%", "column heads Geist Mono 11px", "fade disabled"]) assert.ok(!design.includes(gone), gone);
});

// ten-small-ux-findings, AC-80: DESIGN.md has the rules for a small amount, one blue button, 24px, underlined links and the focus of scroll areas.
test("tsf_ac80_design_md", () => {
  const design = readFileSync(new URL("../../DESIGN.md", import.meta.url), "utf8");
  for (const said of ["A small amount never reads as zero", "One blue button per view", "24px to press", "A link inside a sentence is underlined", "A scroll area takes the focus"]) assert.ok(design.includes(said), said);
});
