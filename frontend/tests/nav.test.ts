import test from "node:test";
import assert from "node:assert/strict";
import { redirectHash } from "../src/lib/nav.ts";

test("redirectHash sends each removed screen, and any path under it, to its replacement", () => {
  assert.equal(redirectHash("#/dashboard"), "#/home");
  assert.equal(redirectHash("#/dashboard/x"), "#/home");
  assert.equal(redirectHash("#/tape"), "#/review");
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
  assert.equal(redirectHash("#/argusWalkthrough"), "#/argus/walkthrough");  // the walkthrough moved under Argus
  assert.equal(redirectHash("#/argus/new"), null);
});

test("redirectHash moves every #/argusWalkthrough address under #/argus/walkthrough, query and segments as written (AC-22a, AC-23, AC-24a..c)", () => {
  assert.equal(redirectHash("#/argusWalkthrough/run"), "#/argus/walkthrough/run");
  assert.equal(redirectHash("#/argusWalkthrough/run/r1"), "#/argus/walkthrough/r1");
  assert.equal(redirectHash("#/argusWalkthrough/r1"), "#/argus/walkthrough/r1");
  assert.equal(redirectHash("#/argusWalkthrough/r%201/c/f/2025-12-31"), "#/argus/walkthrough/r%201/c/f/2025-12-31");
  assert.equal(redirectHash("#/argusWalkthrough/r1/c/f/2030-12-31?basis=action:3"), "#/argus/walkthrough/r1/c/f/2030-12-31?basis=action:3");
  assert.equal(redirectHash("#/argus/walkthrough/r1/c/f/2030-12-31?basis=action:3"), null); // already there
  assert.equal(redirectHash("#/argusWalkthroughs"), null);
});

test("redirectHash sends the company addresses to the company page (research-workbench AC-25, AC-30)", () => {
  assert.equal(redirectHash("#/companies/RWE"), "#/companies/RWE/overview");
  assert.equal(redirectHash("#/companies/RWE?tab=trends"), "#/companies/RWE/data?tab=trends"); // an old ledger link keeps its tab
  assert.equal(redirectHash("#/companies/RWE/facts"), "#/companies/RWE/data");
  assert.equal(redirectHash("#/argus/ledger/RWE"), "#/companies/RWE/data");
  assert.equal(redirectHash("#/argus/ledger"), "#/companies");
  for (const stays of ["#/companies", "#/companies/RWE/overview", "#/companies/RWE/data", "#/companies/RWE/transition", "#/argus/ledgers", "#/argus/ledger/RWE/x"]) assert.equal(redirectHash(stays), null, stays);
});

test("redirectHash leaves every other hash alone", () => {
  assert.equal(redirectHash("#/review"), null);
  assert.equal(redirectHash("#/dashboardx"), null);
  assert.equal(redirectHash(""), null);
});

// App-wide top bar (2026-11-15-app-wide-top-bar spec) retired the sidebar tests: NAV_GROUPS and currentNavIds went with
// the sidebar. The Workspaces menu's links are checked in workspaceCard.test.ts (pr1_menu_items).

