// Spec stewardiq-navigation-design D4: StewardIQ row, More and #63 redirects, for the pages on main.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { WORKSPACES } from "../src/lib/processes.ts";
import { redirectHash } from "../src/lib/nav.ts";
import { sidebarGroupsFor } from "../src/lib/sidebar.ts";

const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
const app = read("../src/App.tsx");
const tabsBlock = app.slice(app.indexOf("const TABS = ["), app.indexOf("] as const", app.indexOf("const TABS = [")));
const TAB_IDS = new Set([...tabsBlock.matchAll(/\{ id: "([^"]+)"/g)].map((m) => m[1]));

const steward = WORKSPACES.find((w) => w.id === "stewardiq")!;

// Final navigation (spec stewardiq-stewardos, slice 8).
test("StewardIQ screens, row and More are the final ones (AC-3, AC-106b)", () => {
  assert.deepEqual(steward.screens, [
    ["#/stewardiq/companies", "Companies"],
    ["#/engagements", "Engagements"],
    ["#/proxybeacon", "Proxy Desk"],
    ["#/whatif", "What-If Simulator"],
    ["#/stewardship/review", "Review Queue"],
    ["#/stewardiq/reports/ledger", "Reports"],
    ["#/agent?mode=rfp", "RFP Answers"],
  ]);
  assert.deepEqual(steward.row, ["#/stewardiq/companies", "#/engagements", "#/proxybeacon", "#/stewardship/review"]);
  assert.deepEqual(steward.more, ["#/whatif", "#/stewardiq/reports/ledger", "#/agent?mode=rfp"]);
});

// The list pane of the research workbench (spec research-workbench, slice 7) replaces the three groups of slice 8 of stewardiq-stewardos.
test("the StewardIQ sidebar has the pages of the Engagement Desk and the consolidated workbench links", () => {
  const groups = sidebarGroupsFor(steward).map((g) => [g.title, g.links.map(([, l]) => l)]);
  assert.deepEqual(groups, [
    ["StewardIQ", ["Today", "Companies", "Engagements", "VOICE influence", "Outlook & Tracker", "Reports", "Standards", "Proxy Desk", "Review Queue", "Settings"]],
  ]);
});

test("every StewardIQ screen names a TABS id, and #/stewardship is the Review Queue (AC-4)", () => {
  for (const [screen] of steward.screens) {
    const href = redirectHash(screen) ?? screen; // #/rfp is redirected into the Agent page (research-workbench slice 8)
    const [first, second] = href.slice(2).split(/[/?]/);
    assert.ok(TAB_IDS.has(first), href);
    if (first === "stewardship") assert.equal(second, "review", href);
  }
});

test("old StewardIQ addresses redirect, keeping the rest of the path (AC-6, AC-7, AC-8, AC-100)", () => {
  const cases: [string, string][] = [
    ["#/stewardiq/war-room/abc", "#/companies/abc/stewardship"],
    ["#/stewardiq/war-room", "#/stewardiq/companies"],
    ["#/issuerWarRoom/abc", "#/companies/abc/stewardship"],
    ["#/issuerWarRoom", "#/stewardiq/companies"],
    ["#/issuer360/abc", "#/companies/abc/stewardship"],
    ["#/issuer360", "#/stewardiq/companies"],
    ["#/stewardiq/monitor", "#/stewardiq/companies"],
    ["#/portfolioMonitor", "#/stewardiq/companies"],
    ["#/stewardiq/triage", "#/stewardship/review"],
    ["#/triage", "#/stewardship/review"],
    ["#/stewardiq/reporting", "#/stewardiq/reports/ledger"],
    ["#/stewardship/reporting", "#/stewardiq/reports/ledger"],
    ["#/stewardship/drafting", "#/engagements/letters"],
  ];
  for (const [from, to] of cases) assert.equal(redirectHash(from), to, from);
  assert.equal(redirectHash("#/stewardiq"), null);
});

test("the Client overlay addresses land on Policy and backtest, whatever follows (slice 5, AC-75)", () => {
  for (const from of ["#/stewardship/mandates", "#/stewardiq/overlay", "#/stewardship/mandates/nordic", "#/stewardiq/overlay/nordic"])
    assert.equal(redirectHash(from), "#/proxybeacon/policy?tab=mandates", from);
  assert.ok(!steward.screens.some(([h]) => h.includes("mandates")));
});

test("the Engagement page, the Priority worklist and the Selection Workbench land on Engagements (AC-92)", () => {
  for (const from of ["#/engagement", "#/stewardship/workbench"]) assert.equal(redirectHash(from), "#/engagements", from);
  for (const from of ["#/selection", "#/stewardiq/selection"]) assert.equal(redirectHash(from), "#/engagements/universes", from);
  assert.equal(redirectHash("#/engagements"), null);
});

// Copied from main when this slice branched off (AC-21).
const OTHERS: Record<string, { screens: [string, string][]; row?: string[]; more?: string[] }> = {
  "argus": {
    "screens": [
      [
        "#/argus/new",
        "New extraction"
      ],
      [
        "#/argus/inspector",
        "Inspector"
      ]
    ],
    "row": [
      "#/argus/new"
    ]
  },
  "rdLab": {
    "screens": [
      ["#/emergingThemes", "Theme Radar"],
      ["#/argus/desk", "Research Desk"],
      ["#/drivers", "Drivers"]
    ],
    "row": ["#/emergingThemes", "#/argus/desk"]
  },
  "dataHub": {
    "screens": [
      ["#/feeds", "Feeds"],
      ["#/securityMaster", "Security Master"],
      ["#/checks", "Data Checks"],
      ["#/release", "Release"],
      ["#/library", "Data Library"]
    ]
  }
};

test("the other workspaces' screens, row and More are unchanged (AC-21)", () => {
  const actual = Object.fromEntries(
    WORKSPACES.filter((w) => w.id !== "stewardiq" && w.id !== "transitionIntel").map((w) => [w.id, { screens: w.screens, row: w.row, more: w.more }]),
  );
  assert.deepEqual(JSON.parse(JSON.stringify(actual)), OTHERS);
});

test("the engage step labels are the final ones (AC-22, AC-94)", () => {
  const engage = steward.processes.find((p) => p.id === "engage")!;
  assert.deepEqual(engage.steps.map((s) => s.label), ["Companies", "Engagements"]);
});

test("the old views of the policy are its tabs, with the version kept (new-screens, slice 9)", () => {
  const cases: [string, string][] = [
    ["#/proxybeacon/policy?view=guidelines", "#/proxybeacon/policy?tab=positions"],
    ["#/proxybeacon/policy?view=guidelines&version=2", "#/proxybeacon/policy?tab=positions&version=2"],
    ["#/proxybeacon/policy?view=seasons", "#/proxybeacon/policy?tab=seasons"],
    ["#/proxybeacon/policy?view=rules&version=3", "#/proxybeacon/policy?tab=tests&version=3"],
    ["#/proxybeacon/policy?view=guidelines&meeting=m1", "#/proxybeacon/policy?tab=mandates&meeting=m1"],
    ["#/proxybeacon/policy?view=whatif", "#/whatif"],
    ["#/proxybeacon/policy?view=whatif&version=2", "#/whatif?version=2"],
  ];
  for (const [from, to] of cases) assert.equal(redirectHash(from), to, from);
  for (const stays of ["#/proxybeacon/policy", "#/proxybeacon/policy?view=backtest", "#/proxybeacon/policy?tab=positions&version=2"]) assert.equal(redirectHash(stays), null, stays);
});
