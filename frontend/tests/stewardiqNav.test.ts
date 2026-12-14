// Spec stewardiq-navigation-design D4: StewardIQ row, More and #63 redirects, for the pages on main.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { WORKSPACES } from "../src/lib/processes.ts";
import { redirectHash } from "../src/lib/nav.ts";

const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
const app = read("../src/App.tsx");
const tabsBlock = app.slice(app.indexOf("const TABS = ["), app.indexOf("] as const", app.indexOf("const TABS = [")));
const TAB_IDS = new Set([...tabsBlock.matchAll(/\{ id: "([^"]+)"/g)].map((m) => m[1]));
const common = read("../src/pages/steward/common.tsx");
const stageBlock = common.slice(common.indexOf("export const STAGE_TABS = ["), common.indexOf("] as const", common.indexOf("STAGE_TABS")));
const STAGES = [...stageBlock.matchAll(/\{ id: "([^"]+)", label: "([^"]+)"/g)].map((m) => ({ id: m[1], label: m[2] }));
const STAGE_IDS = new Set(STAGES.map((s) => s.id));

// D1, in order: address, label, present when, D3 old address and where it lands.
const D1: { href: string; label: string; present: boolean; old?: [string, string] }[] = [
  { href: "#/portfolio-monitoring/emissions", label: "Portfolio Monitor", present: TAB_IDS.has("portfolio-monitoring"), old: ["#/stewardiq/monitor", "#/portfolio-monitoring/emissions"] },
  { href: "#/triage", label: "Triage Inbox", present: TAB_IDS.has("triage"), old: ["#/stewardiq/triage", "#/triage"] },
  { href: "#/issuer360", label: "Issuer 360", present: TAB_IDS.has("issuer360"), old: ["#/stewardiq/war-room/abc", "#/issuer360/abc"] },
  { href: "#/engagements", label: "Engagements", present: TAB_IDS.has("engagements") },
  { href: "#/stewardship/reporting", label: "Reporting", present: STAGE_IDS.has("reporting"), old: ["#/stewardiq/reporting", "#/stewardship/reporting"] },
  { href: "#/stewardship/drafting", label: "Drafting", present: true },
  { href: "#/rfp", label: "RFP Answers", present: true },
];
const present = D1.filter((e) => e.present);
const steward = WORKSPACES.find((w) => w.id === "stewardiq")!;

test("StewardIQ screens, row and More are the present D1 entries in D1 order (AC-3)", () => {
  // ProxyBeacon (spec stewardiq-stewardos, slice 3) leads screens and row; the D1 entries follow in D1 order.
  // What-If Simulator (slice 4) ends screens and leads More.
  assert.deepEqual(steward.screens, [["#/proxybeacon", "ProxyBeacon"], ...present.map((e) => [e.href, e.label]), ["#/whatif", "What-If Simulator"]]);
  assert.deepEqual(steward.row, ["#/proxybeacon", ...D1.slice(0, 5).filter((e) => e.present).map((e) => e.href)]);
  assert.deepEqual(steward.more, ["#/whatif", ...D1.slice(5).map((e) => e.href)]);
});

test("every StewardIQ screen names a TABS id, or a STAGE_TABS id under #/stewardship (AC-4)", () => {
  for (const [href] of steward.screens) {
    const [first, second] = href.slice(2).split("/");
    assert.ok(TAB_IDS.has(first), href);
    if (first === "stewardship") assert.ok(STAGE_IDS.has(second), href);
  }
});

test("#63 addresses of present pages redirect, keeping the rest of the path (AC-6, AC-7, AC-8)", () => {
  const war = D1[2];
  if (war.present) {
    assert.equal(redirectHash("#/stewardiq/war-room/abc"), "#/issuer360/abc");
    assert.equal(redirectHash("#/stewardiq/war-room"), "#/issuer360");
    assert.equal(redirectHash("#/issuerWarRoom/abc"), "#/issuer360/abc");
    assert.equal(redirectHash("#/issuerWarRoom"), "#/issuer360");
  }
  const cases: [number, string, string][] = [
    [0, "#/stewardiq/monitor", "#/portfolio-monitoring/emissions"],
    [0, "#/stewardiq/monitor/x", "#/portfolio-monitoring/emissions"],
    [0, "#/portfolioMonitor", "#/portfolio-monitoring/emissions"],
    [1, "#/stewardiq/triage", "#/triage"],
    [4, "#/stewardiq/reporting", "#/stewardship/reporting"],
  ];
  for (const [i, from, to] of cases) if (D1[i].present) assert.equal(redirectHash(from), to, from);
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

test("an absent page is neither linked nor redirected to (AC-9, AC-10)", () => {
  for (const e of D1.filter((x) => !x.present)) {
    assert.ok(!steward.screens.some(([h]) => h === e.href), e.href);
    assert.ok(!(steward.row ?? []).includes(e.href), e.href);
    assert.ok(!(steward.more ?? []).includes(e.href), e.href);
    assert.equal(redirectHash(e.old![0]), null, e.old![0]);
  }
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

test("STAGE_TABS and the engage step labels are the slice-7 ones (AC-22, AC-94)", () => {
  const expected = ["Drafting", ...(STAGE_IDS.has("reporting") ? ["Reporting"] : [])];
  assert.deepEqual(STAGES.map((s) => s.label), expected);
  const engage = steward.processes.find((p) => p.id === "engage")!;
  assert.deepEqual(engage.steps.map((s) => s.label), ["Issuer 360", "Engagements", "Drafting"]);
});
