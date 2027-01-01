// Theme Radar page (spec theme-radar-screen, slice 2): the rows AC-30 to AC-45 that a component test can reach.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import { EmergingThemesDetector } from "../src/pages/EmergingThemesDetector";
import { ErrorBoundary } from "../src/components/ErrorBoundary";
import { dropRadar } from "../src/lib/useRadar";
import { PanelHost } from "./PanelHost";
import type { RadarResponse, RadarTheme } from "../src/types";

const PERIODS = ["2026-W40", "2026-W41", "2026-W42", "2026-W43", "2026-W44", "2026-W45"];
const theme = (over: Partial<RadarTheme> & { counts: number[] }): RadarTheme => {
  const { counts, ...rest } = over;
  return {
    radar_id: "x", label: "X", flag: "steady", burst: 0, share: 0.1, baseline_share: 0.1, first_period: PERIODS[0], last_period: PERIODS[5],
    status: "none", candidate: null, source_mix: { news: 5 }, company_count: 3, labels: [],
    history: counts.map((n, i) => ({ period: PERIODS[i], mention_count: n, share: n / 100, burst: 0 })), ...rest,
  };
};
const R: RadarResponse = {
  periods: PERIODS,
  companies: [],
  themes: [
    theme({ radar_id: "r1", label: "Sodium-ion batteries", flag: "accelerating", burst: 73.6362, share: 0.2, baseline_share: 0.05, source_mix: { news: 10, filings: 6, regulators: 4 }, company_count: 9, counts: [5, 5, 5, 5, 6, 20], labels: ["cell plant", "grid storage"] }),
    theme({ radar_id: "r2", label: "Small modular reactors", flag: "rising", burst: 3.8918, share: 0.06, baseline_share: 0.04, status: "candidate", candidate: { run_id: "et1", theme_id: "e2" }, source_mix: { news: 6 }, company_count: 5, counts: [0, 4, 4, 4, 4, 6] }),
    theme({ radar_id: "r3", label: "Solid-state transformers", flag: "new", burst: 8.9588, share: 0.05, baseline_share: 0, counts: [0, 0, 0, 0, 0, 5], labels: ["grid transformer"] }),
    theme({ radar_id: "r4", label: "Industrial heat pumps", flag: "steady", status: "promoted", candidate: { run_id: "et0", theme_id: "e4" }, source_mix: { news: 10 }, company_count: 6, counts: [10, 10, 10, 10, 10, 10] }),
    theme({ radar_id: "r5", label: "Green ammonia shipping", flag: "cooling", share: 0.06, baseline_share: 0.12, status: "rejected", candidate: { run_id: "et0", theme_id: "e5" }, source_mix: { news: 3, filings: 3 }, company_count: 4, counts: [12, 12, 12, 12, 12, 6] }),
  ],
};
const CANDIDATE = {
  theme_id: "e2", theme_name: "Small modular reactors", description: "d", first_detected_date: "2026-11-11", signal_velocity: 1.5, breadth: 0.1, persistence: 0,
  novelty: 1, corroborating_sources: [], candidate_sectors_companies: [], rationale: "Two utilities placed firm orders.", economic_rationale: "e", confidence_score: 1,
  action_score: 0, xbrl_corroboration: [], materiality: 0, contradiction: 0, contradiction_evidence: [], company_exposure: [], context_brief: null,
  status: "candidate", cluster_id: "k2", run_id: "et1", created_at: "2026-11-11T09:00:00Z",
};

function setup(radar: RadarResponse | Error = R, radarId: string | null = null, schedule = { enabled: false, interval_hours: 168, universe_path: null }) {
  vi.spyOn(api, "getEmergingThemesSchedule").mockResolvedValue(schedule);
  const load = vi.spyOn(api, "getEmergingThemesRadar").mockImplementation(() => (radar instanceof Error ? Promise.reject(radar) : Promise.resolve(radar)));
  const candidates = vi.spyOn(api, "getEmergingThemesCandidates").mockResolvedValue({ total: 1, candidates: [CANDIDATE] } as never);
  vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
  const view = render(<QueryClientProvider client={createQueryClient()}><PanelHost><EmergingThemesDetector radarId={radarId} /></PanelHost></QueryClientProvider>);
  return { load, candidates, view };
}
const rowIds = () => Array.from(document.querySelectorAll("table[aria-label='Themes on the radar'] tbody tr")).map((r) => r.getAttribute("data-radar-id"));
const dotIds = () => Array.from(document.querySelectorAll("circle[data-radar-id]")).map((c) => c.getAttribute("data-radar-id"));
const press = (selector: string) => fireEvent.click(document.querySelector(selector)!);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Theme Radar page", () => {
  it("lists the themes by jump, the highest first, with their cells", async () => {  // AC-30, AC-31, AC-46
    setup();
    await screen.findByRole("heading", { name: "Theme Radar" });
    await waitFor(() => expect(rowIds()).toEqual(["r1", "r3", "r2", "r4", "r5"]));
    const cells = Array.from(document.querySelectorAll("tr[data-radar-id=r1] td")).map((c) => c.textContent);
    expect(cells).toEqual(["Sodium-ion batteries", "Accelerating", "73.6", "10", "4", "6", "Not a candidate", "9", "5\u20035\u20035\u20035\u20036\u200320"]);
    expect(screen.queryByRole("button", { name: "View candidates" })).toBeNull();
    expect(screen.getByText("Run a scan now")).toBeTruthy(); // closed folds
    expect(await screen.findByText("Automatic schedule")).toBeTruthy();
  });

  it("searches by name and sorts by jump or by mentions in the last scan", async () => {
    setup();
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    fireEvent.change(screen.getByRole("searchbox", { name: "Search theme" }), { target: { value: "sodium" } });
    expect(rowIds()).toEqual(["r1"]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search theme" }), { target: { value: "" } });
    fireEvent.click(within(screen.getByRole("group", { name: "Sort by" })).getByRole("button", { name: "Mentions" }));
    const last = (id: string) => R.themes.find((t) => t.radar_id === id)!.history.at(-1)!.mention_count;
    const ids = rowIds();
    expect(ids.map(last)).toEqual([...ids.map(last)].sort((a, b) => b - a));
  });

  it("orders by jump again after mentions, and shows a dash where a source brought nothing", async () => {
    setup({ ...R, themes: [...R.themes, theme({ radar_id: "r6", label: "No news theme", burst: 1, source_mix: { filings: 2 }, counts: [0, 0, 0, 0, 0, 1] })] });
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    const sort = within(screen.getByRole("group", { name: "Sort by" }));
    fireEvent.click(sort.getByRole("button", { name: "Mentions" }));
    expect(sort.getByRole("button", { name: "Mentions" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(sort.getByRole("button", { name: "Jump" }));
    expect(sort.getByRole("button", { name: "Jump" }).getAttribute("aria-pressed")).toBe("true");
    expect(rowIds()[0]).toBe("r1");
    const cells = Array.from(document.querySelectorAll("table[aria-label='Themes on the radar'] tbody tr[data-radar-id='r6'] td.mono.r")).map((c) => c.textContent);
    expect(cells).toContain("—");
  });

  it("opens the scan form from Scan now, links to Drivers, and says how often the schedule runs when it is on", async () => {
    setup(R, null, { enabled: true, interval_hours: 24, universe_path: null });
    expect(await screen.findByText("Every 24 hours")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Drivers" }).getAttribute("href")).toBe("#/drivers");
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    fireEvent.click(screen.getByRole("button", { name: "Scan now" }));
    expect(await screen.findByText(/Company universe/)).toBeTruthy();
  });

  it("counts every flag and status button over all themes", async () => {  // AC-32
    setup();
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    const texts = (name: string) => within(screen.getByRole("group", { name })).getAllByRole("button").map((b) => b.textContent);
    expect(texts("Trend")).toEqual(["Accelerating 1", "Rising 1", "New 1", "Steady 1", "Cooling 1"]);
    expect(texts("Status")).toEqual(["To review 1", "Already a theme 1", "Rejected 1", "Not a candidate 2"]);
  });

  it("filters: OR within a group, AND across groups, and says when nothing is left", async () => {  // AC-33 to AC-36
    setup();
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    press("[data-flag=rising]");
    expect(document.querySelector("[data-flag=rising]")!.getAttribute("aria-pressed")).toBe("true");
    expect(rowIds()).toEqual(["r2"]);
    expect(dotIds()).toEqual(["r2"]);
    press("[data-flag=cooling]");
    expect(rowIds()).toEqual(["r2", "r5"]);
    press("[data-status=rejected]");
    expect(rowIds()).toEqual(["r5"]);
    press("[data-status=rejected]");
    press("[data-status=promoted]");
    expect(screen.getByText("No theme matches these filters.")).toBeTruthy();
    expect(rowIds()).toEqual([]);
  });

  it("draws a dot per theme and a tail where there are two scans with mentions", async () => {  // AC-37
    setup();
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    expect(screen.getByRole("group", { name: "Theme Radar chart" })).toBeTruthy();
    expect(dotIds()).toHaveLength(5);
    // The list is ordered strongest first, so its first dot is painted last and wins a click where dots overlap (AC-83).
    expect(dotIds()).toEqual(rowIds().reverse());
    const points = (id: string) => document.querySelector(`polyline[data-tail=${id}]`)?.getAttribute("points")?.split(" ").length;
    expect([points("r1"), points("r2"), points("r5"), points("r3")]).toEqual([6, 5, 6, undefined]);
  });

  it("opens the panel from a row, a dot or the address", async () => {  // AC-38, AC-39, AC-44
    setup();
    await screen.findByText("Sodium-ion batteries", { selector: "td" });
    fireEvent.click(document.querySelector("tr[data-radar-id=r1]")!);
    const panel = screen.getByRole("complementary", { name: "Context" });
    expect(within(panel).getByRole("heading", { name: "Sodium-ion batteries" })).toBeTruthy();
    expect(within(panel).getByText("Accelerating jump 73.6 share 20.0% vs 5.0% baseline")).toBeTruthy();
    const rows = within(within(panel).getByRole("table", { name: "Scan history" })).getAllByRole("row");
    expect(rows).toHaveLength(7);
    expect(rows[1].textContent).toBe("2026-W45" + "20" + "20.0%" + "0.0");
    expect(within(panel).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["cell plant", "grid storage"]);
    expect(within(panel).getByText("No candidate yet: this theme has not passed the source and action checks.")).toBeTruthy();
    fireEvent.click(document.querySelector("circle[data-radar-id=r3]")!);
    expect(within(screen.getByRole("complementary", { name: "Context" })).getByRole("heading", { name: "Solid-state transformers" })).toBeTruthy();
    expect(screen.getByText("New this scan: no growth rate until its second scan.")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" }); // the shell's Escape; the panel has no Close button of its own
    expect(screen.queryByRole("complementary", { name: "Context" })).toBeNull();
    cleanup();
    setup(R, "r4");
    expect((await screen.findByRole("complementary", { name: "Context" })).querySelector("h2")!.textContent).toBe("Industrial heat pumps");
  });

  it("decides a candidate from the panel and loads the radar again", async () => {  // AC-40, AC-41
    const { load, candidates } = setup();
    const rejectedRadar = { ...R, themes: R.themes.map((t) => (t.radar_id === "r2" ? { ...t, status: "rejected" as const } : t)) };
    const reject = vi.spyOn(api, "rejectEmergingThemeCandidate").mockImplementation(async () => {
      load.mockResolvedValue(rejectedRadar);
      candidates.mockResolvedValue({ total: 1, candidates: [{ ...CANDIDATE, status: "rejected", decision_reason: "noise" }] } as never);
      return { theme_id: "e2", status: "rejected" };
    });
    await screen.findByText("Small modular reactors", { selector: "td" });
    fireEvent.click(document.querySelector("tr[data-radar-id=r2]")!);
    await screen.findByText("Two utilities placed firm orders.");
    expect((screen.getByRole("button", { name: "Promote" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "noise" } });
    fireEvent.click(screen.getByRole("button", { name: "Not a candidate" }));
    await waitFor(() => expect(reject).toHaveBeenCalledWith("et1", "e2", "noise"));
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
    // AC-75: after the reload the status is Rejected and the panel shows the reason.
    await waitFor(() => expect(document.querySelector("tr[data-radar-id=r2]")!.textContent).toContain("Rejected"));
    expect(await screen.findByText('Rejected — "noise"')).toBeTruthy();
  });

  it("says once when the radar or a candidate cannot be loaded", async () => {  // AC-42, AC-45
    setup(new Error("500: boom"));
    expect((await screen.findByRole("alert")).textContent).toBe("The radar could not be loaded: boom.Try again");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    cleanup();
    const { candidates } = setup();
    candidates.mockRejectedValue(new Error("500: boom"));
    await screen.findByText("Small modular reactors", { selector: "td" });
    fireEvent.click(document.querySelector("tr[data-radar-id=r2]")!);
    expect((await screen.findByRole("alert")).textContent).toBe("Candidates could not be loaded: boom.Try again");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("explains an empty radar", async () => {  // AC-43
    setup({ periods: [], themes: [], companies: [] });
    expect(await screen.findByText("No themes yet. Run a scan below, or turn on the automatic schedule.")).toBeTruthy();
  });

  it("loads the radar again after a crash and Try again", async () => {  // AC-62
    vi.spyOn(console, "error").mockImplementation(() => {});
    const broken = { ...R, themes: [{ ...R.themes[0], history: "x" as never }, ...R.themes.slice(1)] };
    const qc = createQueryClient();
    vi.spyOn(api, "getEmergingThemesSchedule").mockResolvedValue({ enabled: false, interval_hours: 168, universe_path: null });
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    const load = vi.spyOn(api, "getEmergingThemesRadar").mockResolvedValueOnce(broken).mockResolvedValue(R);
    render(<QueryClientProvider client={qc}><ErrorBoundary onReset={() => dropRadar(qc)}><EmergingThemesDetector /></ErrorBoundary></QueryClientProvider>);
    await screen.findByText("This screen stopped working");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(rowIds()).toEqual(["r1", "r3", "r2", "r4", "r5"]));
    expect(load).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("This screen stopped working")).toBeNull();
  });
});
