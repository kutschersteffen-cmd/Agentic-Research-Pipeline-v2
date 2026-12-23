import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { alsoWaiting, stepStatusLine } from "../src/lib/workspaceCard.ts";
import { WORKSPACES } from "../src/lib/processes.ts";

test("AC-20: DESIGN.md no longer promises a status line on the card", () => {
  // Walk up to the repo root: Stryker runs this file from a sandbox copy one or two folders deeper.
  const up = ["../../", "../../../", "../../../../"].map((p) => new URL(`${p}DESIGN.md`, import.meta.url));
  const design = readFileSync(up.find((u) => existsSync(u)) ?? up[0], "utf8");
  assert.ok(!design.includes("a status in the signal colour when someone is needed"));
});

// Night Desk release 2 (docs/superpowers/specs/2026-11-08-night-desk-status-design.md).
const D = "2026-11-08T10:00:00Z";
test("r2 AC-3: 3 waiting", () => assert.deepEqual(stepStatusLine("wait", 3, 0, null), { text: "3 waiting on you", tone: "wait" }));
test("r2 AC-4: 1 waiting wins over idle", () => assert.deepEqual(stepStatusLine("idle", 1, 0, null), { text: "1 waiting on you", tone: "wait" }));
test("r2: waiting wins over failed", () => assert.deepEqual(stepStatusLine("failed", 2, 0, null), { text: "2 waiting on you", tone: "wait" }));
test("r2 AC-5: 2 decisions open", () => assert.deepEqual(stepStatusLine("done", 0, 2, null), { text: "2 decisions open", tone: "wait" }));
test("r2 AC-6: 1 decision open", () => assert.deepEqual(stepStatusLine("done", 0, 1, null), { text: "1 decision open", tone: "wait" }));
test("r2 AC-7: running", () => assert.deepEqual(stepStatusLine("now", 0, 0, null), { text: "Running", tone: "now" }));
test("r2 AC-8: failed", () => assert.deepEqual(stepStatusLine("failed", 0, 0, D), { text: "Last run failed", tone: "failed" }));
test("r2 AC-9: done with date", () => assert.deepEqual(stepStatusLine("done", 0, 0, D, "en-GB"), { text: "Done · 8 Nov", tone: "done" }));
test("r2 AC-10: idle", () => assert.deepEqual(stepStatusLine("idle", 0, 0, null), { text: "No runs yet", tone: "idle" }));
test("r2 AC-19b: workspace order unchanged", () =>
  assert.deepEqual(WORKSPACES.map((w) => w.name), ["StewardIQ", "Argus View", "Design Studio", "Theme Lab", "Data Hub"]));

// Start page simplified (docs/superpowers/specs/2026-11-15-start-page-simplified-design.md).
const W = (review: number, decisions: number, ballots: number, total = review + decisions + ballots) => ({ review, decisions, ballots, total });
test("wc_also_waiting", () => {
  assert.deepEqual(alsoWaiting(W(0, 15, 3)), [
    { text: "15 stewardship decisions also wait, in Review Queue →", href: "#/stewardship/review" },
    { text: "3 ballots also wait, in ProxyBeacon →", href: "#/proxybeacon/ballots" },
  ]);
  assert.deepEqual(alsoWaiting(W(1, 1, 0)), [{ text: "1 stewardship decision also waits, in Review Queue →", href: "#/stewardship/review" }]);
  assert.deepEqual(alsoWaiting(W(0, 0, 1)), [{ text: "1 ballot also waits, in ProxyBeacon →", href: "#/proxybeacon/ballots" }]);
  assert.deepEqual(alsoWaiting(W(5, 0, 0)), []);
});
