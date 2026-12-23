import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { alsoWaiting } from "../src/lib/workspaceCard.ts";
import { WORKSPACES } from "../src/lib/processes.ts";

test("AC-20: DESIGN.md no longer promises a status line on the card", () => {
  // Walk up to the repo root: Stryker runs this file from a sandbox copy one or two folders deeper.
  const up = ["../../", "../../../", "../../../../"].map((p) => new URL(`${p}DESIGN.md`, import.meta.url));
  const design = readFileSync(up.find((u) => existsSync(u)) ?? up[0], "utf8");
  assert.ok(!design.includes("a status in the signal colour when someone is needed"));
});

test("r2 AC-19b: workspace order unchanged", () =>
  assert.deepEqual(WORKSPACES.map((w) => w.name), ["StewardIQ", "Argus View", "Design Studio", "Theme Lab", "Data Hub"]));

// Start page simplified (docs/superpowers/specs/2026-11-15-start-page-simplified-design.md).
const W = (review: number, decisions: number, ballots: number, total = review + decisions + ballots) => ({ review, decisions, ballots, total });
test("wc_also_waiting", () => {
  assert.deepEqual(alsoWaiting(W(0, 15, 3)), [
    { text: "15 stewardship decisions also wait, in Review Queue →", href: "#/stewardship/review" },
    { text: "3 ballots also wait, in Proxy Desk →", href: "#/proxybeacon" },
  ]);
  assert.deepEqual(alsoWaiting(W(1, 1, 0)), [{ text: "1 stewardship decision also waits, in Review Queue →", href: "#/stewardship/review" }]);
  assert.deepEqual(alsoWaiting(W(0, 0, 1)), [{ text: "1 ballot also waits, in Proxy Desk →", href: "#/proxybeacon" }]);
  assert.deepEqual(alsoWaiting(W(5, 0, 0)), []);
});
