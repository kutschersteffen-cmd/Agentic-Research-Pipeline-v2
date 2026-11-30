// R&D Lab Overview cards (spec theme-radar-screen, slice 3): AC-81 to AC-85.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import { typedApi } from "../src/api/typedClient";
import { RdLabOverview } from "../src/components/RdLabOverview";
import type { RadarCompany, RadarResponse, RadarTheme, RunManifest } from "../src/types";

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
const run = (over: Partial<RunManifest>) => ({ run_id: "t1", run_type: "theme", status: "completed", created_at: "2026-11-29T10:00:00Z", params: {}, ...over }) as RunManifest;

function setup(response: RadarResponse | Error, runs: RunManifest[] | null = []) {
  vi.spyOn(api, "getEmergingThemesRadar").mockImplementation(() => (response instanceof Error ? Promise.reject(response) : Promise.resolve(response)));
  return render(<QueryClientProvider client={createQueryClient()}><RdLabOverview runs={runs} /></QueryClientProvider>);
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

  it("counts screened and exposed companies from the newest theme run, and the themes waiting for review", async () => {
    vi.spyOn(typedApi, "GET").mockResolvedValue({
      data: { run_id: "t2", thresholds: { pure_play: 0.5, majority: 0.3, partial: 0.1 }, rows: [{ tier: "pure_play", needs_check: false }, { tier: "out", needs_check: true }, { tier: "partial", needs_check: false }] },
      response: new Response(null, { status: 200 }),
    } as never);
    setup(radar([]), [run({ run_id: "t1" }), run({ run_id: "t2", created_at: "2026-11-30T10:00:00Z" }), run({ run_id: "t3", run_type: "extraction", created_at: "2026-12-01T10:00:00Z" })]);
    const kpis = within(await screen.findByRole("group", { name: "R&D Lab at a glance" }));
    await waitFor(() => expect(kpis.getByText("COMPANIES SCREENED").parentElement!.textContent).toContain("3"));
    expect(kpis.getByText("EXPOSED").parentElement!.textContent).toContain("2");
    expect(kpis.getByText("THEMES TO REVIEW").parentElement!.textContent).toContain("1");
    expect(kpis.getByText(/ON THE RADAR/).parentElement!.textContent).toContain("1 accelerating");
  });
});
