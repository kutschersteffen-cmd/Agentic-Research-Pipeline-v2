// Design Studio redesign, slice 1 (spec design-studio-redesign): AC-1, AC-2, AC-5, AC-6, AC-7.
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ListPane } from "../src/components/workbench/ListPane";
import { TransitionWorkbench } from "../src/pages/transition/TransitionWorkbench";
import { WORKSPACES } from "../src/lib/processes";
import { DESIGN_STUDIO_GROUPS, sidebarGroupsFor, sidebarWorkspace } from "../src/lib/sidebar";

const studio = WORKSPACES.find((w) => w.id === "transitionIntel")!;

afterEach(cleanup);

describe("Design Studio sidebar", () => {
  it("shows the consolidated Design Studio workbench links", () => {
    expect(sidebarGroupsFor(sidebarWorkspace("#/transitionIntel"))).toBe(DESIGN_STUDIO_GROUPS);
    expect(DESIGN_STUDIO_GROUPS.map((g) => g.title)).toEqual(["Design Studio"]);
    expect(DESIGN_STUDIO_GROUPS.flatMap((g) => g.links.map((l) => l.join(" → ")))).toEqual([
      "#/transition/reference → Reference Library",
      "#/transition/workbench → Schema Workbench (new)",
      "#/definitions/extraction → Schemas & Indicators",
      "#/transitionBarrier → Transition Barriers",
      "#/transition/plans → Plan Assessments",
    ]);
  });

  it("every Design Studio route shows it, and the Schema Workbench route keeps Argus View's group (AC-3, AC-4)", () => {
    for (const h of ["#/transition/plans", "#/transition/company/RWE", "#/transitionBarrier", "#/portfolio-monitoring", "#/transition/reference", "#/transition/evidence", "#/argus/new/transition_plan"])
      expect(sidebarWorkspace(h).id, h).toBe("transitionIntel");
    expect(sidebarGroupsFor(sidebarWorkspace("#/definitions/extraction")).map((g) => g.title)).toEqual(["Argus View"]);
  });

  it("marks exactly one link as the current page (AC-5)", () => {
    render(<ListPane workspace="transitionIntel" hash="#/transition/plans" onPick={() => {}} />);
    const current = within(screen.getByRole("complementary", { name: "Design Studio" })).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["Plan Assessments"]);
  });

  it.each([["#/transition/company/iss_volt", "Plan Assessments"], ["#/transitionBarrier/cell/PWR-T1/China", "Transition Barriers"]])("%s stays under its menu entry (barriers-plan-pages AC-1b)", (hash, name) => {
    render(<ListPane workspace="transitionIntel" hash={hash} onPick={() => {}} />);
    expect(screen.getByRole("link", { name }).getAttribute("aria-current")).toBe("page");
  });
});

describe("Design Studio workspace entry", () => {
  it("lists the slice 1 screens, row, more and purpose (AC-6)", () => {
    expect(studio.purpose).toBe("Look up standards, build the schemas ARP reads reports with, and see what blocks a transition plan and which portfolios it touches.");
    expect(studio.screens).toEqual([
      ["#/transition/reference", "Reference Library"], ["#/portfolio-monitoring", "Portfolio analytics"], ["#/transition/schemas", "Extraction Schemas"], ["#/transition/indicators", "Plan Indicators"],
      ["#/transition/plans", "Plan Assessments"], ["#/transitionBarrier", "Transition Barriers"], ["#/transition/pathways", "Policies & Pathways"], ["#/transition/evidence", "Evidence & Action-Barriers"],
      ["#/argus/new/transition_plan", "Transition Plans"],
    ]);
    expect(studio.row).toEqual(studio.screens.slice(0, 8).map(([href]) => href));
    expect(studio.more).toEqual(["#/argus/new/transition_plan"]);
  });

  it("runs the monitoring and the climate process (AC-7)", () => {
    expect(studio.processes.map((p) => p.id)).toEqual(["monitor", "climate"]);
    const [monitor, climate] = studio.processes;
    expect(monitor.steps.map((s) => s.label)).toEqual(["Holdings Intake", "Alerts", "StewardIQ · Engagements"]);
    expect(climate.steps[0].label).toBe("Portfolio analytics");
  });
});

describe("Removed Design Studio screens", () => {
  it.each([
    ["frameworks", "/transition/reference"], ["frameworks/fw_1", "/transition/reference"], ["scorecard", "/transition/reference"],
    ["rules", "/portfolio-monitoring/monitoring"], ["assessments", "/transition/plans"],
  ])("the old address %s opens %s", (old, now) => {
    const Where = () => <output>{useLocation().pathname}</output>;
    render(
      <MemoryRouter initialEntries={[`/transition/${old}`]}>
        <Routes>
          <Route path={`/transition/${old}`} element={<TransitionWorkbench params={old.split("/")} />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByRole("status").textContent).toBe(now);
  });
});
