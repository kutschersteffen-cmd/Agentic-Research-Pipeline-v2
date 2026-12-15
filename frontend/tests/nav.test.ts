import test from "node:test";
import assert from "node:assert/strict";
import { redirectHash } from "../src/lib/nav.ts";

test("redirectHash sends each removed screen, and any path under it, to its replacement", () => {
  assert.equal(redirectHash("#/dashboard"), "#/home");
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
  assert.equal(redirectHash("#/companies/RWE?tab=trends"), "#/companies/RWE/data?tab=trends"); // an old ledger link keeps its tab
  assert.equal(redirectHash("#/companies/RWE/facts"), "#/companies/RWE/data");
  assert.equal(redirectHash("#/argus/ledger/RWE"), "#/companies/RWE/data");
  assert.equal(redirectHash("#/argus/ledger"), "#/companies");
  for (const stays of ["#/companies", "#/companies/RWE/overview", "#/companies/RWE/data", "#/companies/RWE/transition", "#/argus/ledgers", "#/argus/ledger/RWE/x"]) assert.equal(redirectHash(stays), null, stays);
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
  assert.equal(redirectHash("#/history"), "#/argus/runs");
  assert.equal(redirectHash("#/history/rA"), "#/argus/runs?run=rA");
  assert.equal(redirectHash("#/argus/walkthrough/rA"), "#/argus/inspector/rA");
  assert.equal(redirectHash("#/argus/walkthrough"), "#/argus/inspector");
  assert.equal(redirectHash("#/argus/run/rA"), null);
  assert.equal(redirectHash("#/argus/runs?run=rA"), null);
});

test("analyst shortcuts retain the run, portfolio task or ledger filter", () => {
  for (const kind of ["identity", "discovery", "transition_barrier_derivation"]) {
    assert.equal(redirectHash(`#/review/${kind}/R%2F2`), "#/inbox?run=R%2F2");
  }
  for (const task of ["ask", "profiles", "analytics", "emissions", "holdings", "monitoring"]) {
    assert.equal(redirectHash(`#/portfolio-monitoring/${task}?portfolio=p1`), null);
  }
  assert.equal(redirectHash("#/argus/ledger/C?tab=trends"), "#/companies/C/data?tab=trends");
  assert.equal(redirectHash("#/voting?meeting=m1"), "#/proxybeacon?meeting=m1");
  assert.equal(redirectHash("#/xbrl"), "#/companies?task=xbrl");
});

test("issuer and engagement bookmarks carry their original selection", () => {
  assert.equal(redirectHash("#/portfolioMonitor/C1"), "#/issuer360/C1");
  assert.equal(redirectHash("#/selection/U1"), "#/engagements/universes?programme=U1");
  assert.equal(redirectHash("#/engagement/C1"), "#/engagements?company=C1");
});
