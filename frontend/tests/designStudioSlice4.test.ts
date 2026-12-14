// Spec design-studio-redesign slice 4 (AC-80..83): the Financed emissions tab and where the old Portfolio Monitor goes.
import test from "node:test";
import assert from "node:assert/strict";
import { SHOWN_SUB_TABS, SUB_TABS, openingSubTab } from "../src/lib/subTabs.ts";
import { redirectHash } from "../src/lib/nav.ts";
import { WORKSPACES, workspaceOfRoute } from "../src/lib/processes.ts";

test("Portfolio analytics shows Analytics, Financed emissions, Alerts and Company profiles in that order", () => {
  const label = (id: string) => SUB_TABS.find((t) => t.id === id)?.label;
  assert.deepEqual(SHOWN_SUB_TABS.map(label), ["Analytics", "Financed emissions", "Alerts", "Company profiles"]);
  assert.equal(openingSubTab("emissions"), "emissions");
});

test("the old Portfolio Monitor addresses land on Issuer 360 (spec stewardiq-stewardos, slice 8)", () => {
  for (const from of ["#/portfolioMonitor", "#/stewardiq/monitor"]) assert.equal(redirectHash(from), "#/issuer360", from);
});

test("StewardIQ no longer links the tab, and the tab shows Design Studio's sidebar", () => {
  const steward = WORKSPACES.find((w) => w.id === "stewardiq")!;
  // The Portfolio Monitor screen is gone from StewardIQ (spec stewardiq-stewardos, slice 8); the component lives on in the tab.
  assert.ok(!steward.screens.some(([href]) => href === "#/portfolio-monitoring/emissions"));
  assert.ok(!steward.row?.includes("#/portfolio-monitoring/emissions"));
  for (const hash of ["#/portfolio-monitoring", "#/portfolio-monitoring/emissions", "#/portfolio-monitoring/monitoring"]) {
    assert.equal(workspaceOfRoute(hash), "transitionIntel", hash);
  }
});
