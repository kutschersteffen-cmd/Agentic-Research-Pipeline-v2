// R&D Lab target state, slice 1 (spec rd-lab-target-state): AC-3, AC-7, AC-14, AC-66, AC-75.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { RdLabHead } from "../src/components/RdLabHead";
import { createQueryClient } from "../src/lib/queryClient";
import { WORKSPACES, rowLinks } from "../src/lib/processes";
import { EmergingThemesDetector } from "../src/pages/EmergingThemesDetector";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("R&D Lab row and hubs", () => {
  it("AC-3: the row, More and labels of the rdLab workspace", () => {
    const w = WORKSPACES.find((x) => x.id === "rdLab")!;
    // Spec rd-lab-stepper: the three steps in order, Research Desk, and Value Chain under More; Themes and the universe page are unlisted.
    expect(w.row).toEqual(["#/emergingThemes", "#/taxonomy", "#/theme", "#/argus/desk"]);
    expect(w.more).toEqual(["#/valueChain"]);
    expect(w.screens.find(([h]) => h === "#/emergingThemes")![1]).toBe("1 · Theme Radar");
    expect(rowLinks(w)[0]).toEqual(["#/rdLab", "Overview"]);
    expect(w.name).toBe("Theme Lab");
    expect(w.short).toBeUndefined();
  });
});

describe("shared R&D Lab head", () => {
  it("AC-66: title, purpose, actions, and nothing before the h1", () => {
    const { container } = render(<RdLabHead title="X" purpose="Y" actions={<button>Z</button>} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("X");
    expect(screen.getByText("Y")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Z" })).toBeTruthy();
    expect(container.querySelector(".page-bar")!.firstElementChild!.tagName).toBe("H1"); // no drawing, no breadcrumb (Steffen 2026-12-22)
  });
});

describe("Theme Radar head", () => {
  it("AC-75: the radar page has its title alone in the head", async () => {
    vi.spyOn(api, "getEmergingThemesSchedule").mockResolvedValue({ enabled: false, interval_hours: 168, universe_path: null });
    vi.spyOn(api, "getEmergingThemesRadar").mockResolvedValue({ periods: [], companies: [], themes: [] } as never);
    vi.spyOn(api, "getEmergingThemesCandidates").mockResolvedValue({ total: 0, candidates: [] } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "listDossiers").mockResolvedValue({ items: [] } as never);
    const { container } = render(<QueryClientProvider client={createQueryClient()}><EmergingThemesDetector radarId="r1" /></QueryClientProvider>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Theme Radar");
    expect(container.querySelector(".page-bar")!.textContent).toBe("Theme Radar");
  });
});
