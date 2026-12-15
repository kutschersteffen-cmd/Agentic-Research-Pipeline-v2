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
const common = read("../src/pages/steward/common.tsx");
const stageBlock = common.slice(common.indexOf("export const STAGE_TABS = ["), common.indexOf("] as const", common.indexOf("STAGE_TABS")));
const STAGES = [...stageBlock.matchAll(/\{ id: "([^"]+)", label: "([^"]+)"/g)].map((m) => ({ id: m[1], label: m[2] }));
const STAGE_IDS = new Set(STAGES.map((s) => s.id));

const steward = WORKSPACES.find((w) => w.id === "stewardiq")!;

// Final navigation (spec stewardiq-stewardos, slice 8).
test("StewardIQ screens, row and More are the final ones (AC-3, AC-106b)", () => {
  assert.deepEqual(steward.screens, [
    ["#/issuer360", "Issuer 360"],
    ["#/engagements", "Engagements"],
    ["#/stewardship/drafting", "Drafting"],
    ["#/proxybeacon", "ProxyBeacon"],
    ["#/whatif", "What-If Simulator"],
    ["#/stewardship/review", "Review Queue"],
    ["#/stewardship/reporting", "Reporting"],
    ["#/rfp", "RFP Answers"],
  ]);
  assert.deepEqual(steward.row, ["#/issuer360", "#/engagements", "#/proxybeacon", "#/stewardship/review"]);
  assert.deepEqual(steward.more, ["#/whatif", "#/stewardship/drafting", "#/stewardship/reporting", "#/rfp"]);
});

// The list pane of the research workbench (spec research-workbench, slice 7) replaces the three groups of slice 8 of stewardiq-stewardos.
test("the StewardIQ list pane has the workbench groups and no More (AC-59, AC-101)", () => {
  const groups = sidebarGroupsFor(steward).map((g) => [g.title, g.links.map(([, l]) => l)]);
  assert.deepEqual(groups, [
    ["StewardIQ", ["Overview"]],
    ["Engage", ["Issuer 360", "Engagements", "Universes", "Drafting"]],
    ["Vote · ProxyBeacon", ["ProxyBeacon", "Policy", "SEC lab", "Shadow and audit", "What-If"]],
    ["Review and report", ["Review Queue", "Reporting"]],
  ]);
});

test("every StewardIQ screen names a TABS id, or a STAGE_TABS id under #/stewardship (AC-4)", () => {
  for (const [screen] of steward.screens) {
    const href = redirectHash(screen) ?? screen; // #/rfp is redirected into the Agent page (research-workbench slice 8)
    const [first, second] = href.slice(2).split(/[/?]/);
    assert.ok(TAB_IDS.has(first), href);
    if (first === "stewardship") assert.ok(STAGE_IDS.has(second), href);
  }
});

test("old StewardIQ addresses redirect, keeping the rest of the path (AC-6, AC-7, AC-8, AC-100)", () => {
  const cases: [string, string][] = [
    ["#/stewardiq/war-room/abc", "#/issuer360/abc"],
    ["#/stewardiq/war-room", "#/issuer360"],
    ["#/issuerWarRoom/abc", "#/issuer360/abc"],
    ["#/issuerWarRoom", "#/issuer360"],
    ["#/stewardiq/monitor", "#/issuer360"],
    ["#/portfolioMonitor", "#/issuer360"],
    ["#/stewardiq/triage", "#/stewardship/review"],
    ["#/triage", "#/stewardship/review"],
    ["#/stewardiq/reporting", "#/stewardship/reporting"],
  ];
  for (const [from, to] of cases) assert.equal(redirectHash(from), to, from);
  assert.equal(redirectHash("#/stewardiq"), null);
});

test("the Client overlay addresses land on Policy and backtest, whatever follows (slice 5, AC-75)", () => {
  for (const from of ["#/stewardship/mandates", "#/stewardiq/overlay", "#/stewardship/mandates/nordic", "#/stewardiq/overlay/nordic"])
    assert.equal(redirectHash(from), "#/proxybeacon/policy", from);
  assert.ok(!steward.screens.some(([h]) => h.includes("mandates")) && !STAGE_IDS.has("mandates"));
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
        "#/argus/walkthrough",
        "Walkthrough"
      ]
    ],
    "row": [
      "#/argus/new"
    ]
  },
  "rdLab": {
    "screens": [
      ["#/emergingThemes", "1 · Theme Radar"],
      ["#/taxonomy", "2 · Define theme"],
      ["#/theme", "3 · Theme Builder"],
      ["#/argus/desk", "Research Desk"],
      ["#/valueChain", "Value Chain Explorer"],
      ["#/drivers", "Drivers"]
    ],
    "row": ["#/emergingThemes", "#/taxonomy", "#/theme", "#/argus/desk"],
    "more": ["#/valueChain"]
  },
  "dataHub": {
    "screens": [
      [
        "#/feeds",
        "Feeds"
      ],
      [
        "#/issues",
        "Issues"
      ],
      [
        "#/smartSearch",
        "Smart Search"
      ],
      [
        "#/outputs",
        "Outputs"
      ],
      [
        "#/securityMaster",
        "Security Master"
      ],
      [
        "#/library",
        "Data Library"
      ],
      [
        "#/search",
        "Search"
      ]
    ],
    "row": [
      "#/feeds",
      "#/issues",
      "#/library",
      "#/outputs",
      "#/securityMaster"
    ]
  }
};

test("the other workspaces' screens, row and More are unchanged (AC-21)", () => {
  const actual = Object.fromEntries(
    WORKSPACES.filter((w) => w.id !== "stewardiq" && w.id !== "transitionIntel").map((w) => [w.id, { screens: w.screens, row: w.row, more: w.more }]),
  );
  assert.deepEqual(JSON.parse(JSON.stringify(actual)), OTHERS);
});

test("STAGE_TABS and the engage step labels are the final ones (AC-22, AC-94)", () => {
  assert.deepEqual(STAGES.map((s) => s.label), ["Drafting", "Reporting", "Review Queue"]);
  const engage = steward.processes.find((p) => p.id === "engage")!;
  assert.deepEqual(engage.steps.map((s) => s.label), ["Issuer 360", "Engagements", "Drafting"]);
});
