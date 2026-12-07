// R&D Lab Overview cards (spec theme-radar-screen, slice 3): AC-81 to AC-85.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import { typedApi } from "../src/api/typedClient";
import { RdLabOverview } from "../src/components/RdLabOverview";
import type { RadarCompany, RadarResponse, RadarTheme } from "../src/types";

const hist = (n: number) => [{ period: "2026-W45", mention_count: n, share: 0.1, burst: 5 }];
const theme = (id: string, flag: RadarTheme["flag"], status: RadarTheme["status"] = "none"): RadarTheme => ({
  radar_id: id, label: `Theme ${id}`, flag, burst: 5, share: 0.1, baseline_share: 0.05, first_period: "2026-W45", last_period: "2026-W45", status,
  candidate: null, source_mix: { news: 4 }, company_count: 3, labels: [], history: hist(20 + id.length),
});
const company = (n: number, over: Partial<RadarCompany> = {}): RadarCompany => ({
  company_id: `c${n}`, name: `Company ${n}`, radar_id: "r1", theme: "Theme r1", action_strength: 90 - n, strongest_action: "capex",
  strongest_claim: "New 8 GWh cell line, start 2027.", source_count: 6, ...over,
});
const radar = (companies: RadarCompany[]): RadarResponse => ({
  periods: ["2026-W45"], companies, themes: [theme("r1", "accelerating", "candidate"), theme("r2", "rising"), theme("r3", "steady")],
});

function setup(response: RadarResponse | Error) {
  vi.spyOn(api, "getEmergingThemesRadar").mockImplementation(() => (response instanceof Error ? Promise.reject(response) : Promise.resolve(response)));
  return render(<QueryClientProvider client={createQueryClient()}><RdLabOverview /></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.location.hash = "";
});

describe("R&D Lab Overview cards", () => {
  it("ranks the first ten companies and shows the chart", async () => {  // AC-81, AC-82
    setup(radar(Array.from({ length: 12 }, (_, i) => company(i + 1, i === 0 ? { name: "Varn Cell Works", action_strength: 94 } : i === 10 ? { name: "Eleventh Co" } : {}))));
    expect(await screen.findByRole("heading", { name: "Who is putting money behind the rising themes" })).toBeTruthy();
    const table = await screen.findByRole("table", { name: "Companies by action strength" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(10);
    expect(Array.from(rows[0].querySelectorAll("td")).map((c) => c.textContent)).toEqual(["1", "Varn Cell Works", "Theme r1", "Capex · New 8 GWh cell line, start 2027.", "94", "6"]);
    expect(screen.queryByText("Eleventh Co")).toBeNull();
    expect(screen.getByRole("heading", { name: "What is gaining momentum" })).toBeTruthy();
    expect(document.querySelectorAll("svg[aria-label='Theme Radar chart'] circle[data-radar-id]")).toHaveLength(3);
    expect(screen.getByRole("link", { name: "Open Theme Radar" }).getAttribute("href")).toBe("#/emergingThemes");
  });

  it("labels only the ten strongest themes in the overview chart", async () => {
    const themes = Array.from({ length: 14 }, (_, i) => ({ ...theme(`x${i}`, "rising"), burst: 1 + i * 0.5, history: [{ period: "2026-W45", mention_count: 10 + i * 6, share: 0.1, burst: 5 }] }));
    setup({ periods: ["2026-W45"], companies: [], themes });
    await waitFor(() => expect(document.querySelectorAll("svg[aria-label='Theme Radar chart'] circle[data-radar-id]")).toHaveLength(14));
    const labels = Array.from(document.querySelectorAll("svg[aria-label='Theme Radar chart'] text.radar-label"));
    expect(labels.length).toBeLessThanOrEqual(10);
    expect(labels.length).toBeGreaterThan(0);
  });

  it("opens a theme from its dot", async () => {  // AC-83
    setup(radar([]));
    await screen.findByRole("heading", { name: "What is gaining momentum" });
    await waitFor(() => expect(document.querySelector("circle[data-radar-id=r2]")).not.toBeNull());
    fireEvent.click(document.querySelector("circle[data-radar-id=r2]")!);
    expect(window.location.hash).toBe("#/emergingThemes/r2");
  });

  it("says once when the radar cannot load, and when nobody has acted", async () => {  // AC-84, AC-85
    setup(new Error("500: boom"));
    expect((await screen.findByRole("alert")).textContent).toBe("The radar could not be loaded: boom");
    cleanup();
    setup(radar([]));
    expect(await screen.findByText("No company has acted on a rising theme yet.")).toBeTruthy();
    cleanup();
    setup({ periods: [], themes: [], companies: [] });
    expect(await screen.findByText("No scans yet.")).toBeTruthy();
  });

  it("shows only the two radar cards, without a statistics row", async () => {
    const get = vi.spyOn(typedApi, "GET");
    setup(radar([]));
    await screen.findByRole("heading", { name: "What is gaining momentum" });
    expect(screen.queryByRole("group", { name: "R&D Lab at a glance" })).toBeNull();
    expect(get).not.toHaveBeenCalled();
  });
});
