// Design Studio redesign, slice 1 (spec design-studio-redesign): AC-1, AC-2, AC-5, AC-6, AC-7, AC-8.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { AppSidebar } from "../src/components/AppSidebar";
import { TransitionWorkbench } from "../src/pages/transition/TransitionWorkbench";
import { createQueryClient } from "../src/lib/queryClient";
import { WORKSPACES } from "../src/lib/processes";
import { DESIGN_STUDIO_GROUPS, sidebarGroupsFor, sidebarWorkspace } from "../src/lib/sidebar";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const studio = WORKSPACES.find((w) => w.id === "transitionIntel")!;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Design Studio sidebar", () => {
  it("shows the six groups in order, with the links of the slice 1 table (AC-1, AC-2)", () => {
    expect(sidebarGroupsFor(sidebarWorkspace("#/transitionIntel"))).toBe(DESIGN_STUDIO_GROUPS);
    expect(DESIGN_STUDIO_GROUPS.map((g) => g.title)).toEqual(["Design Studio", "Frameworks", "Portfolio", "Schemas", "Plans and barriers", "Rules and scoring"]);
    expect(DESIGN_STUDIO_GROUPS.flatMap((g) => g.links.map((l) => l.join(" → ")))).toEqual([
      "#/transitionIntel → Overview",
      "#/transition/frameworks → Frameworks", "#/transition/frameworks/new → New framework",
      "#/portfolio-monitoring → Portfolio analytics",
      "#/definitions/extraction → Schema Workbench", "#/transition/schemas → Extraction Schemas", "#/transition/indicators → Plan Indicators",
      "#/transition/plans → Plan Analysis", "#/transitionBarrier → Transition Barriers", "#/transition/pathways → Policies & Pathways", "#/transition/evidence → Evidence & Action-Barriers",
      "#/transition/scorecard → Scorecard", "#/transition/rules → Rules", "#/transition/assessments → Assessments & Rankings",
    ]);
  });

  it("every Design Studio route shows it, and the Schema Workbench route keeps Argus View's groups (AC-3, AC-4)", () => {
    for (const h of ["#/transition/plans", "#/transition/company/RWE", "#/transitionBarrier", "#/portfolio-monitoring", "#/transition/frameworks", "#/transition/frameworks/new", "#/transition/rules", "#/argus/new/transition_plan"])
      expect(sidebarWorkspace(h).id, h).toBe("transitionIntel");
    expect(sidebarGroupsFor(sidebarWorkspace("#/definitions/extraction")).map((g) => g.title)).toEqual(["Argus View", "Data"]);
  });

  it("marks exactly one link as the current page (AC-5)", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
      return json(path === "/api/runs" ? { runs: [] } : path === "/api/review/items" ? { items: [] } : {});
    }));
    render(<QueryClientProvider client={createQueryClient()}><AppSidebar hash="#/transition/plans" needsYou={null} onSearch={() => {}} /></QueryClientProvider>);
    const current = within(screen.getByRole("navigation", { name: "Main", hidden: true })).getAllByRole("link", { hidden: true }).filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["Plan Analysis"]);
  });
});

describe("Design Studio workspace entry", () => {
  it("lists the slice 1 screens, row, more and purpose (AC-6)", () => {
    expect(studio.purpose).toBe("Identify themes and turn them into frameworks: what to read, what blocks it, how to score, and which portfolios it touches.");
    expect(studio.screens).toEqual([
      ["#/transition/frameworks", "Frameworks"], ["#/portfolio-monitoring", "Portfolio analytics"], ["#/transition/schemas", "Extraction Schemas"], ["#/transition/indicators", "Plan Indicators"],
      ["#/transition/plans", "Plan Analysis"], ["#/transitionBarrier", "Transition Barriers"], ["#/transition/pathways", "Policies & Pathways"], ["#/transition/evidence", "Evidence & Action-Barriers"],
      ["#/transition/scorecard", "Scorecard"], ["#/transition/rules", "Rules"], ["#/transition/assessments", "Assessments & Rankings"], ["#/argus/new/transition_plan", "Transition Plans"],
    ]);
    expect(studio.row).toEqual(studio.screens.slice(0, 11).map(([href]) => href));
    expect(studio.more).toEqual(["#/argus/new/transition_plan"]);
  });

  it("starts with the Implement a theme process and relabels two steps (AC-7)", () => {
    expect(studio.processes.map((p) => p.id)).toEqual(["framework", "monitor", "climate"]);
    const [framework, monitor, climate] = studio.processes;
    expect(framework).toEqual({
      id: "framework", title: "Implement a theme", cadence: "When a theme is ready in Theme Lab", outcome: "A ratified framework that ARP can assess companies with.",
      steps: [
        { tab: "transition", sub: "frameworks", label: "Frameworks", does: "Pick a Theme Lab theme or start blank, set standards, sectors and unit.", handsOn: "Framework draft" },
        { tab: "transition", sub: "schemas", label: "Extraction Schemas", does: "Choose or build the schema ARP reads reports with.", handsOn: "Schema" },
        { tab: "transition", sub: "frameworks", label: "Ratify", does: "A second person ratifies the version; it goes live.", handsOn: "Live framework" },
      ],
    });
    expect(monitor.steps.map((s) => s.label)).toEqual(["Holdings Intake", "Alerts", "StewardIQ · Engagements"]);
    expect(climate.steps[0].label).toBe("Portfolio analytics");
  });
});

describe("Design Studio placeholders", () => {
  // AC-8 asked for placeholder pages until their slice landed; with slice 5 none is left, so each page is the real one.
  it("no Design Studio page says it comes with the next update any more (AC-8)", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
      return json(path.endsWith("/screen-rules") ? { rules: [] } : path.endsWith("/api/me") ? {} : []);
    }));
    render(<QueryClientProvider client={createQueryClient()}><TransitionWorkbench params={["rules"]} /></QueryClientProvider>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Rules");
    expect(await screen.findByText("No rules of this kind yet.")).toBeTruthy();
    expect(screen.queryByText("This page comes with the next Design Studio update.")).toBeNull();
  });
});
