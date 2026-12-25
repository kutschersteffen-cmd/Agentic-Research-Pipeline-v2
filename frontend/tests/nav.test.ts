import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { redirectHash } from "../src/lib/nav.ts";

test("redirectHash sends each removed screen, and any path under it, to its replacement", () => {
  assert.equal(redirectHash("#/dashboard"), "#/home");
  assert.equal(redirectHash("#/taxonomy/new"), "#/rdLab/graph");
  assert.equal(redirectHash("#/taxonomy/draft"), "#/rdLab/graph");
  assert.equal(redirectHash("#/dashboard/x"), "#/home");
  assert.equal(redirectHash("#/tape"), "#/inbox");
  assert.equal(redirectHash("#/identity"), "#/argus/new");
  assert.equal(redirectHash("#/identity/abc"), "#/argus/new");
  assert.equal(redirectHash("#/discovery"), "#/argus/new");
});

test("redirectHash sends the old Extraction screens into the Argus flow (AC-62..64)", () => {
  assert.equal(redirectHash("#/extraction"), "#/argus");
  assert.equal(redirectHash("#/extraction/companies/auto"), "#/argus");
  assert.equal(redirectHash("#/argusUniverse"), "#/argus/new");
  assert.equal(redirectHash("#/discovery/x"), "#/argus/new");
  assert.equal(redirectHash("#/transitionPlan"), "#/argus/new/transition_plan");
  assert.equal(redirectHash("#/transitionPlan/x"), "#/argus/new/transition_plan");
  assert.equal(redirectHash("#/argusWalkthrough"), "#/argus/inspector");  // the walkthrough moved under Argus, then into the Inspector (slice 5)
  assert.equal(redirectHash("#/argus/new"), null);
});

test("redirectHash moves every #/argusWalkthrough address into #/argus/inspector, query and segments as written (AC-22a, AC-23, AC-24a..c, slice 5)", () => {
  assert.equal(redirectHash("#/argusWalkthrough/run"), "#/argus/inspector");
  assert.equal(redirectHash("#/argusWalkthrough/run/r1"), "#/argus/inspector/r1");
  assert.equal(redirectHash("#/argusWalkthrough/r1"), "#/argus/inspector/r1");
  assert.equal(redirectHash("#/argusWalkthrough/r%201/c/f/2025-12-31"), "#/argus/inspector/r%201/c/f/2025-12-31");
  assert.equal(redirectHash("#/argusWalkthrough/r1/c/f/2030-12-31?basis=action:3"), "#/argus/inspector/r1/c/f/2030-12-31?basis=action:3");
  assert.equal(redirectHash("#/argus/inspector/r1/c/f/2030-12-31?basis=action:3"), null); // already there
  assert.equal(redirectHash("#/argusWalkthroughs"), null);
});

test("redirectHash sends the company addresses to the company page (research-workbench AC-25, AC-30)", () => {
  assert.equal(redirectHash("#/companies/RWE"), "#/companies/RWE/overview");
  assert.equal(redirectHash("#/companies/RWE?tab=trends"), "#/companies/RWE/ledger?open=financials"); // an old ledger link opens the block that took its tab's place
  assert.equal(redirectHash("#/companies/RWE/facts"), "#/companies/RWE/ledger");
  assert.equal(redirectHash("#/argus/ledger/RWE"), "#/companies/RWE/ledger");
  assert.equal(redirectHash("#/companies/RWE/data?tab=holdings"), "#/companies/RWE/ledger?open=portfolios");
  assert.equal(redirectHash("#/companies/RWE/ledger?tab=activities"), "#/companies/RWE/ledger?open=themes");
  assert.equal(redirectHash("#/argus/ledger/RWE?tab=segments"), "#/companies/RWE/ledger?open=segments");
  assert.equal(redirectHash("#/companies/RWE/data?tab=nonsense"), "#/companies/RWE/ledger");
  assert.equal(redirectHash("#/companies/RWE/data"), "#/companies/RWE/ledger");
  assert.equal(redirectHash("#/argus/ledger"), "#/companies");
  for (const stays of ["#/companies", "#/companies/RWE/overview", "#/companies/RWE/ledger", "#/companies/RWE/ledger?open=risks", "#/companies/RWE/transition", "#/argus/ledgers", "#/argus/ledger/RWE/x"]) assert.equal(redirectHash(stays), null, stays);
});

test("redirectHash leaves every other hash alone", () => {
  assert.equal(redirectHash("#/inbox"), null);
  assert.equal(redirectHash("#/dashboardx"), null);
  assert.equal(redirectHash(""), null);
});

// App-wide top bar (2026-11-15-app-wide-top-bar spec) retired the sidebar tests: NAV_GROUPS and currentNavIds went with
// the sidebar. The Workspaces menu's links are checked in workspaceCard.test.ts (pr1_menu_items).


test("redirectHash moves the old Argus run screens to their new pages (research-workbench AC-43)", () => {
  assert.equal(redirectHash("#/argus/monitor/rA"), "#/argus/run/rA");
  assert.equal(redirectHash("#/argus/monitor"), "#/argus");
  assert.equal(redirectHash("#/argus/ratings/r1"), "#/argus");
  assert.equal(redirectHash("#/argus/settings"), "#/argus"); // the settings are part of the Extraction Profile step
  assert.equal(redirectHash("#/argus/settings?flow=F1"), "#/argus/F1/3");
  assert.equal(redirectHash("#/history"), "#/argus/runs");
  assert.equal(redirectHash("#/history/rA"), "#/argus/runs?run=rA");
  assert.equal(redirectHash("#/argus/walkthrough/rA"), "#/argus/inspector/rA");
  assert.equal(redirectHash("#/argus/walkthrough"), "#/argus/inspector");
  assert.equal(redirectHash("#/argus/run/rA"), null);
  assert.equal(redirectHash("#/argus/runs?run=rA"), null);
});

test("redirectHash sends the pages the five Theme Lab steps replaced to those steps", () => {
  const moved: [string, string | null][] = [
    ["#/taxonomy", "#/rdLab/graph"], ["#/taxonomy/authority", "#/rdLab/graph"], ["#/taxonomy/library", "#/rdLab"],
    ["#/taxonomy/theme/t1", "#/rdLab/theme/t1"], ["#/taxonomy/open/t1", "#/rdLab/theme/t1"], ["#/taxonomy/theme/t1/ratify", "#/rdLab/theme/t1"],
    ["#/taxonomy/graph/t1/2", "#/rdLab/activities/t1/2"],
    ["#/theme", "#/rdLab/companies"], ["#/theme/r1", "#/rdLab/run/r1"], ["#/rdLab/match", "#/rdLab/companies"], ["#/rdLab/match/r1/review", "#/rdLab/run/r1"],
    ["#/rdLab/new", "#/rdLab/graph"], ["#/themes", "#/rdLab"], ["#/themes/d1", "#/rdLab"], ["#/valueChain", "#/rdLab"], ["#/designStrategy", "#/rdLab"],
    ["#/rdLab", null], ["#/rdLab/graph/t1/2", null], ["#/rdLab/results/t1/2", null],
  ];
  for (const [from, to] of moved) assert.equal(redirectHash(from), to, from);
});

test("the old schema and benchmark addresses open the Schema Workbench and the Benchmarks page (schema-workbench-a AC-81)", () => {
  for (const [old, now] of [
    ["definitions", "workbench"], ["definitions/extraction", "workbench"], ["definitions/extraction/sch_a%20b", "workbench/sch_a%20b"], ["definitions/extraction/sch_a?theme=t1", "workbench/sch_a?theme=t1"],
    ["definitions/extraction?theme=t1", "workbench/new?theme=t1"], ["definitions/extraction?draft=d1&return=%23%2Fx", "workbench/new?draft=d1&return=%23%2Fx"], ["definitions/extraction?x=1", "workbench?x=1"],
    ["definitions/benchmarks", "benchmarks"], ["definitions/benchmarks/bm_1/2?schema=s&draft=d", "benchmarks/bm_1/2?schema=s&draft=d"],
    ["transition/schemas?theme=t1", "workbench/new?theme=t1"], ["transition/indicators", "workbench"], ["transition/indicators/tp_1?x=1", "workbench?x=1"],
  ]) assert.equal(redirectHash(`#/${old}`), `#/transition/${now}`, old);
  for (const now of ["#/transition/workbench/new?theme=t1", "#/transition/benchmarks/bm_1", "#/transition/plans"]) assert.equal(redirectHash(now), null, now);
});

test("only the redirect table names the old schema addresses (schema-workbench-a AC-83)", () => {
  const src = new URL("../src/", import.meta.url);
  const naming = readdirSync(src, { recursive: true, encoding: "utf8" })
    .filter((f) => /\.(ts|tsx|css)$/.test(f) && !f.startsWith("api/schema.gen"))
    .filter((f) => /["'`#]\/(definitions\/(extraction|benchmarks)|transition\/(schemas|indicators))\b/.test(readFileSync(new URL(f, src), "utf8").replace(/\/api\/transition\/\w+/g, "")));
  assert.deepEqual(naming, []); // the table in lib/nav.ts names their parts
});

test("new-screens slice 8: Argus Documents and the Refine screen are gone and their addresses go to the places that took over (AC-57)", () => {
  assert.equal(redirectHash("#/argus/docs"), "#/library?kind=documents");
  assert.equal(redirectHash("#/agent/refine"), "#/agent");
  assert.equal(redirectHash("#/agent/refine/rfp/p7"), "#/agent?mode=rfp&project=p7");
  // a deck stays at its own address: Agent ARP moves one that belongs to a presentation, and a deck of the report builder has no other place
  assert.equal(redirectHash("#/agent/refine/deck/d1"), null);
  assert.equal(redirectHash("#/agent/refine/rfp"), "#/agent"); // no id: nothing to open
  assert.equal(redirectHash("#/agent/refine/deck"), "#/agent");
  assert.equal(redirectHash("#/agent"), null);
});
