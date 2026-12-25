// Spec new-screens, slice 6 (AC-51, AC-52): where the removed Design Studio pages go, and that no link we build still relies on that redirect.
import { expect, it as test } from "vitest";
import { paletteItems } from "../src/lib/commandPalette";
import { redirectHash } from "../src/lib/nav";
import { stepHref, WORKSPACES } from "../src/lib/processes";
import { conditionHref, proposeCellHref, proposeSectorHref } from "../src/lib/transitionWorkbench";
import { workspaceHref } from "../src/lib/workbench";

test("the removed Design Studio addresses land on the new places", () => {
  const to: [string, string][] = [
    ["#/transitionIntel", "#/transition/workbench"],
    ["#/transition/pathways", "#/transitionBarrier"],
    ["#/transition/pathways/sectors", "#/transitionBarrier?tab=pathways"],
    ["#/transition/pathways/cell/PWR-T1/European%20Union", "#/transitionBarrier/propose/PWR-T1/European%20Union"],
    ["#/transition/pathways/sector/Steel", "#/transitionBarrier/pathways/Steel"],
    ["#/transition/evidence", "#/transition/plans"],
    ["#/transition/evidence/RWE", "#/transition/company/RWE?tab=questions"],
  ];
  for (const [from, expected] of to) expect(redirectHash(from), from).toBe(expected);
});

test("the new Design Studio addresses are not redirected", () => {
  for (const hash of ["#/transition/workbench", "#/transition/plans", "#/transition/company/RWE?tab=money", "#/transitionBarrier", "#/transitionBarrier?tab=pathways", "#/transitionBarrier/cell/S1/EU"])
    expect(redirectHash(hash), hash).toBe(null);
});

test("no step, screen, palette entry or built address of Design Studio relies on a redirect", () => {
  const built = [conditionHref("STL-D1"), proposeCellHref("S1", "EU"), proposeSectorHref("Steel"), ...WORKSPACES.map((w) => workspaceHref(w.id))];
  const studio = WORKSPACES.filter((w) => w.id === "transitionIntel");
  const steps = studio.flatMap((w) => w.processes.flatMap((p) => p.steps.filter((s) => !s.planned).map(stepHref)));
  const screens = studio.flatMap((w) => w.screens.map(([href]) => href));
  const palette = paletteItems([], []).map((i) => i.href).filter((h) => /^#\/(transition|taxonomy|schema)/.test(h));
  // Only the Transition pages: other steps (Load holdings, Presentations) move in other slices of the spec.
  for (const href of [...built, ...steps, ...screens, ...palette].filter((h) => /^#\/transition/.test(h))) expect(redirectHash(href), href).toBe(null);
});
