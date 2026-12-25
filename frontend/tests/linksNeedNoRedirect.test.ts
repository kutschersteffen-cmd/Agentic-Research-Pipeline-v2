// Spec new-screens, AC-52 (slices 6, 8, 9): no link of the navigation relies on a redirect. Each address that a sidebar, a workspace row, its More menu
// or a process step links is opened as it stands.
import test from "node:test";
import assert from "node:assert/strict";
import { WORKSPACES } from "../src/lib/processes.ts";
import { redirectHash } from "../src/lib/nav.ts";
import { sidebarGroupsFor } from "../src/lib/sidebar.ts";

/** Links that still lead through a redirect because the slice that moves them is not built yet (slices 6 and 8 of the spec). */
const WAITING_FOR_ITS_SLICE = new Set<string>(["#/rfp", "#/reporting", "#/portfolios/load"]);

const stepHref = (tab: string, sub?: string): string => `#/${tab}${sub ? `/${sub}` : ""}`;

test("no link of the navigation relies on a redirect (AC-52)", () => {
  const hrefs = new Set<string>();
  for (const w of WORKSPACES) {
    for (const [href] of w.screens) hrefs.add(href);
    for (const href of [...(w.row ?? []), ...(w.more ?? [])]) hrefs.add(href);
    for (const group of sidebarGroupsFor(w)) for (const [href] of group.links) hrefs.add(href);
    for (const p of w.processes) for (const s of p.steps) if (!s.planned) hrefs.add(stepHref(s.tab, s.sub));
  }
  const relying = [...hrefs].filter((h) => !WAITING_FOR_ITS_SLICE.has(h) && redirectHash(h) !== null).map((h) => `${h} -> ${redirectHash(h)}`);
  assert.deepEqual(relying, []);
});
