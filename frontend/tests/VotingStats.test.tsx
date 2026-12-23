import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { downloadFile } from "../src/api/client";
import { StewardIQList } from "../src/components/workbench/StewardIQList";
import { VotingStats } from "../src/features/stewardiq/proxybeacon/VotingStats";
import { dashboardsApi, downloadExport, widgetRows, type Dashboard, type Widget } from "../src/features/stewardiq/proxybeacon/dashboards";
import { votingStatsApi, type Stats } from "../src/features/stewardiq/proxybeacon/votingStats";

vi.mock("../src/api/client", async (importOriginal) => ({ ...(await importOriginal<typeof import("../src/api/client")>()), downloadFile: vi.fn().mockResolvedValue(undefined) }));

vi.mock("../src/features/stewardiq/proxybeacon/dashboards", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/features/stewardiq/proxybeacon/dashboards")>()),
  widgetRows: vi.fn(),
  downloadExport: vi.fn().mockResolvedValue(undefined),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.mocked(downloadFile).mockClear();
});

const figures = (items: number, against: number) => ({ meetings: 2, items, voted: items, against_management: against, against_pct: items ? Math.round((against / items) * 10000) / 100 : 0 });
const row = (key: string, items: number, against: number) => ({ key, ...figures(items, against) });
const LINE = {
  meeting_id: "m1", meeting_date: "2025-05-01", company: "Alpha AG", country: "DE", item_id: "i1", item_number: "2",
  description: "Approve remuneration report", categories: ["SECTION 14A SAY-ON-PAY VOTES"], proponent: "issuer",
  management_recommendation: "for", vote: "against", against_management: true, rationale: "3.2.8 clawback missing", source: "vds",
};

function mockApi(loaded = true) {
  const stats = vi.spyOn(votingStatsApi, "stats").mockImplementation(async (group, f, extra = {}): Promise<Stats> => {
    if (!loaded) return { totals: figures(0, 0), rows: [] };
    const named = f.company ? 4 : 6;
    const rows: Record<string, ReturnType<typeof row>[]> = {
      year: [row("2024", 1, 1), row("2025", 5, 2)],
      source: [row("npx_urth_demo", 4, 1), row("vds", 6, 3)],
      category: [row("DIRECTOR ELECTIONS", 2, 1), row("ENVIRONMENT OR CLIMATE", 1, 1)],
      region: [row("Europe (ex-UK)", 4, 3), row("North America", 2, 0)],
      sector: [row("Unknown", 6, 3)],
      company: [row("Alpha AG", 4, 3), row("Beta Inc", 2, 0)].filter((r) => !extra.name || r.key.toLowerCase().includes(extra.name.toLowerCase())).filter((r) => !f.company || r.key === f.company),
    };
    return { totals: figures(named, 3), rows: rows[group] ?? [] };
  });
  const lines = vi.spyOn(votingStatsApi, "lines").mockResolvedValue({ total: 1, items: [LINE] });
  return { stats, lines };
}

function renderAt(url: string) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <VotingStats />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("VotingStats", () => {
  it.each(["overview", "company", "benchmark", "categories"])("says no voting data is loaded, with no figures, on the %s view", async (view) => {
    mockApi(false);
    renderAt(`/proxybeacon/analytics?view=${view}`);
    expect(await screen.findByText("No voting data is loaded.")).toBeTruthy();
    expect(screen.queryByLabelText("Figures")).toBeNull();
  });

  it("shows the five figures, the tables and the vote lines, and narrows them by the filters", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics");
    expect((await screen.findByLabelText("Figures")).textContent).toContain("6Items");
    expect(await screen.findByText("Vote lines (1)")).toBeTruthy();
    expect(screen.getByText("3.2.8 clawback missing")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "vds" } });
    fireEvent.click(screen.getByLabelText("Against management only"));
    await waitFor(() => expect(stats).toHaveBeenCalledWith("year", expect.objectContaining({ source: "vds", againstOnly: true }), {}));
  });

  it("asks for a company first, then shows that company's figures; the company is in the address", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics?view=company&source=vds");
    expect(await screen.findByText("Pick a company.")).toBeTruthy();
    expect(screen.queryByLabelText("Figures")).toBeNull();
    fireEvent.change(screen.getByLabelText("Search company"), { target: { value: "Alp" } });
    fireEvent.click(await screen.findByRole("button", { name: /Alpha AG/ }));
    expect(await screen.findByText("Change company")).toBeTruthy();
    await waitFor(() => expect(stats).toHaveBeenCalledWith("year", expect.objectContaining({ company: "Alpha AG", source: "vds" }), {}));
    expect(await screen.findByLabelText("Figures")).toBeTruthy();
  });

  it("puts a company name that matches no company into the search box", async () => {
    mockApi();
    renderAt("/proxybeacon/analytics?view=company&company=Gamma");
    const box = (await screen.findByLabelText("Search company")) as HTMLInputElement;
    await waitFor(() => expect(box.value).toBe("Gamma"));
    expect(screen.queryByLabelText("Figures")).toBeNull();
  });

  it("ranks the benchmark by against % and narrows a company table by region", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics?view=benchmark");
    expect(await screen.findByText("Europe (ex-UK)")).toBeTruthy();
    expect(stats).toHaveBeenCalledWith("region", expect.anything(), { sort: "against_pct" });
    fireEvent.click(within(screen.getByRole("group", { name: "Group by" })).getByRole("button", { name: "Company" }));
    fireEvent.change(await screen.findByLabelText("Region"), { target: { value: "North America" } });
    await waitFor(() => expect(stats).toHaveBeenCalledWith("company", expect.objectContaining({ region: "North America" }), { sort: "against_pct" }));
  });

  it("filters the vote lines to a clicked category", async () => {
    const { lines } = mockApi();
    renderAt("/proxybeacon/analytics?view=categories");
    fireEvent.click(await screen.findByRole("button", { name: "ENVIRONMENT OR CLIMATE" }));
    await waitFor(() => expect(lines).toHaveBeenCalledWith(expect.objectContaining({ category: "ENVIRONMENT OR CLIMATE" }), 0));
    expect(await screen.findByText("Clear category")).toBeTruthy();
  });

  it("downloads the filtered lines as CSV and Excel", async () => {
    mockApi();
    renderAt("/proxybeacon/analytics?source=vds&against=1");
    fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
    fireEvent.click(screen.getByRole("button", { name: "Download Excel" }));
    expect(downloadFile).toHaveBeenNthCalledWith(1, expect.stringMatching(/votes\/export\?format=csv&source=vds&against_only=true$/), "votes.csv");
    expect(downloadFile).toHaveBeenNthCalledWith(2, expect.stringContaining("format=xlsx"), "votes.xlsx");
  });

  it("takes q from the address when a link changes it while the screen is open", async () => {
    const { lines } = mockApi();
    function Jump() {
      const go = useNavigate();
      return <button type="button" onClick={() => go("/proxybeacon/analytics?q=climate")}>jump</button>;
    }
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter initialEntries={["/proxybeacon/analytics?q=old"]}>
          <Jump />
          <VotingStats />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(((await screen.findByLabelText("Search")) as HTMLInputElement).value).toBe("old");
    fireEvent.click(screen.getByRole("button", { name: "jump" }));
    await waitFor(() => expect((screen.getByLabelText("Search") as HTMLInputElement).value).toBe("climate"));
    await waitFor(() => expect(lines).toHaveBeenCalledWith(expect.objectContaining({ q: "climate" }), 0));
  });

  it("moves a page beyond the end back to the last page", async () => {
    const { lines } = mockApi();
    lines.mockResolvedValue({ total: 150, items: [LINE] });
    renderAt("/proxybeacon/analytics?page=200");
    await waitFor(() => expect(lines).toHaveBeenCalledWith(expect.anything(), 1));
    expect(await screen.findByText("Page 2 of 2")).toBeTruthy();
  });

  it("shows an alert when a stats table fails to load", async () => {
    const { stats } = mockApi();
    const ok = stats.getMockImplementation()!;
    stats.mockImplementation(async (group, f, extra) => {
      if (group === "region") throw new Error("boom");
      return ok(group, f, extra);
    });
    renderAt("/proxybeacon/analytics?view=benchmark");
    expect((await screen.findByRole("alert")).textContent).toBe("boom");
  });

  it("has no split-vote controls", async () => {
    mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByText("Vote lines (1)");
    expect(screen.queryByText(/split.?vote/i)).toBeNull();
  });

  it("copies the charts on screen and the filters of a view into a new dashboard and shows it on the Dashboards tab", async () => {
    mockApi();
    const stored: Dashboard[] = [];
    const put = vi.spyOn(dashboardsApi, "put").mockImplementation(async (d) => { stored.push(d); return d; });
    vi.spyOn(dashboardsApi, "list").mockImplementation(async () => stored.map((d) => ({ id: d.id, title: d.title, widgets: d.widgets.length })));
    vi.spyOn(dashboardsApi, "get").mockImplementation(async (id) => stored.find((d) => d.id === id)!);
    renderAt("/proxybeacon/analytics?source=vds");
    fireEvent.click(await screen.findByRole("button", { name: "Save as dashboard" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    const saved = put.mock.calls[0][0];
    expect(saved.widgets.map((w) => [w.group_by, w.chart, w.filters.source])).toEqual([["year", "bar", ["vds"]], ["category", "heatmap", ["vds"]]]);
    expect(await screen.findByRole("button", { name: "+ Add widget" })).toBeTruthy();
  });
});

/** The block (controls and chart or table) a `Show as` select belongs to; Overview has one per grouping. */
const blockOf = (showAs: HTMLElement) => within(showAs.closest(".pb-bar2")!.parentElement as HTMLElement);

describe("Dashboards tab", () => {
  const widget = (title: string, group_by: Widget["group_by"] = "year"): Widget => ({ title, group_by, measure: "items", chart: "table", filters: { year: [], company: [], category: [], country: [], region: [], sector: [], source: [], proponent: [], fund: [], legal_entity: [], against_only: false, q: null } });
  const stored = { id: "d1", title: "T1", widgets: [widget("W1"), widget("W2", "category"), widget("W3", "region")] };

  function openDashboard() {
    mockApi();
    vi.mocked(widgetRows).mockResolvedValue([row("2025", 5, 2)]);
    vi.spyOn(dashboardsApi, "list").mockResolvedValue([{ id: "d1", title: "T1", widgets: 3 }]);
    vi.spyOn(dashboardsApi, "get").mockResolvedValue(stored);
    return renderAt("/proxybeacon/analytics?view=dashboards&id=d1");
  }

  it("removes a widget, saves, and keeps the others in their order", async () => {
    const put = vi.spyOn(dashboardsApi, "put").mockImplementation(async (d) => d);
    openDashboard();
    await screen.findByRole("region", { name: "W2" });
    expect(screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"))).toEqual(["W1", "W2", "W3"]);
    fireEvent.click(within(screen.getByRole("region", { name: "W2" })).getByRole("button", { name: "Remove" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][0].widgets.map((w) => w.title)).toEqual(["W1", "W3"]);
  });

  it("exports one widget as PowerPoint and the whole dashboard as Excel", async () => {
    openDashboard();
    const card = await screen.findByRole("region", { name: "W1" });
    fireEvent.click(within(within(card).getByRole("group", { name: "Export W1" })).getByRole("button", { name: "PPTX" }));
    await waitFor(() => expect(downloadExport).toHaveBeenCalledWith("W1", [stored.widgets[0]], "pptx"));
    fireEvent.click(within(screen.getByRole("group", { name: "Export dashboard" })).getByRole("button", { name: "XLSX" }));
    await waitFor(() => expect(downloadExport).toHaveBeenCalledWith("T1", stored.widgets, "xlsx"));
  });

  it("adds a heat map widget that needs a second group", async () => {
    const put = vi.spyOn(dashboardsApi, "put").mockImplementation(async (d) => d);
    openDashboard();
    await screen.findByRole("region", { name: "W1" });
    fireEvent.click(screen.getByRole("button", { name: "+ Add widget" }));
    const form = screen.getByRole("form", { name: "Widget" });
    fireEvent.change(within(form).getByLabelText("Group by"), { target: { value: "category" } });
    fireEvent.change(within(form).getByLabelText("Show as"), { target: { value: "heatmap" } });
    expect((within(form).getByLabelText("Split by") as HTMLSelectElement).value).toBe("year");
    fireEvent.click(within(form).getByRole("button", { name: "Add widget" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put.mock.calls[0][0].widgets[3]).toMatchObject({ title: "Category by year", group_by: "category", then_by: "year", chart: "heatmap" });
  });

  it("asks for every category and year for a heat map, and says when other charts show only the largest groups", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByLabelText("Figures");
    const showAs = await screen.findAllByLabelText("Show as");
    expect((showAs[1] as HTMLSelectElement).value).toBe("heatmap"); // the category block starts as a heat map
    await waitFor(() => expect(stats).toHaveBeenCalledWith("category", expect.anything(), expect.objectContaining({ then_by: "year", limit: 40, then_limit: 12 })));
    fireEvent.change(showAs[1], { target: { value: "bar" } });
    fireEvent.change(await blockOf(showAs[1]).findByLabelText("Split by"), { target: { value: "region" } });
    await waitFor(() => expect(stats).toHaveBeenCalledWith("category", expect.anything(), expect.objectContaining({ then_by: "region", limit: 12, then_limit: 6 })));
    expect(await screen.findByText("An item with several categories counts in each.")).toBeTruthy();
  });

  it("offers only measures that add up for a donut, and none for a treemap", async () => {
    mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByLabelText("Figures");
    const [showAs] = await screen.findAllByLabelText("Show as");
    const block = blockOf(showAs);
    fireEvent.change(showAs, { target: { value: "donut" } });
    const measure = (await block.findByLabelText("Measure")) as HTMLSelectElement;
    expect([...measure.options].map((o) => o.text)).toEqual(["Items", "Voted", "Against management"]);
    fireEvent.change(showAs, { target: { value: "treemap" } });
    expect(block.queryByLabelText("Measure")).toBeNull();
  });

  it("shows an error, not 'Nothing to show', when the split query fails, and keeps the chart choice when a filter changes", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByLabelText("Figures");
    const [showAs] = await screen.findAllByLabelText("Show as");
    fireEvent.change(showAs, { target: { value: "bar" } });
    const base = stats.getMockImplementation()!;
    stats.mockImplementation(async (group, f, extra = {}) => {
      if (extra.then_by) throw new Error("500: boom");
      return base(group, f, extra);
    });
    fireEvent.change(await blockOf(showAs).findByLabelText("Split by"), { target: { value: "region" } });
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
    expect(screen.queryByText("Nothing to show.")).toBeNull();
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "vds" } });
    await waitFor(() => expect(stats).toHaveBeenCalledWith("year", expect.objectContaining({ source: "vds" }), {}));
    expect((screen.getAllByLabelText("Show as")[0] as HTMLSelectElement).value).toBe("bar");
  });
});

describe("StewardIQList", () => {
  it("lists the Proxy Desk views and picks Voting Analytics", () => {
    const onPick = vi.fn();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <StewardIQList hash="#/proxybeacon/analytics" search="" onPick={onPick} />
      </QueryClientProvider>,
    );
    expect(screen.queryByText("Dashboards")).toBeNull();
    fireEvent.click(screen.getByText("Voting Analytics"));
    expect(onPick).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Collapse Proxy Desk views" }));
    expect(screen.getByRole("button", { name: "Expand Proxy Desk views" })).toBeTruthy();
  });

  it("opens Overview with the year as bars and the category by year as a heat map, and shows the tables on request", async () => {
    mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByLabelText("Figures");
    const [byYear, byCategory] = await screen.findAllByLabelText("Show as");
    expect((byYear as HTMLSelectElement).value).toBe("bar");
    expect((byCategory as HTMLSelectElement).value).toBe("heatmap");
    const labels = (await screen.findAllByRole("img")).map((i) => i.getAttribute("aria-label"));
    expect(labels).toEqual(expect.arrayContaining([expect.stringContaining("Bar chart"), expect.stringContaining("Heat map")]));
    fireEvent.change(byYear, { target: { value: "table" } });
    expect(blockOf(byYear).getByRole("table")).toBeTruthy();
    fireEvent.change(byYear, { target: { value: "donut" } });
    expect((await screen.findAllByRole("img")).some((i) => i.getAttribute("aria-label")?.includes("Donut"))).toBe(true);
  });

  it("asks the stats route for a second grouping when a heat map needs one", async () => {
    const { stats } = mockApi();
    renderAt("/proxybeacon/analytics");
    await screen.findByLabelText("Figures");
    const showAs = await screen.findAllByLabelText("Show as");
    fireEvent.change(showAs[1], { target: { value: "heatmap" } }); // the category block
    await waitFor(() => expect(stats).toHaveBeenCalledWith("category", expect.anything(), expect.objectContaining({ then_by: "year" })));
  });

  it("downloads the Excel report of a fund within the screen's filters, on Overview and Company but not Benchmark", async () => {
    mockApi();
    vi.spyOn(votingStatsApi, "funds").mockResolvedValue([
      { fund_id: "1:1", name: "Alpha Growth", legal_entity: "Alpha Asset Management", meetings: 3 },
      { fund_id: "1:2", name: "Beta Index 600", legal_entity: "Beta Funds S.A.", meetings: 1 },
    ]);
    vi.spyOn(votingStatsApi, "fundGroups").mockResolvedValue([{ name: "Beta only", fund_ids: ["1:2"] }]);
    renderAt("/proxybeacon/analytics?source=vds");
    fireEvent.click(await screen.findByRole("button", { name: "Excel report" }));
    const panel = screen.getByRole("group", { name: "Excel report" });
    expect((within(panel).getByRole("button", { name: "Download report" }) as HTMLButtonElement).disabled).toBe(false); // all funds
    fireEvent.change(within(panel).getByLabelText("Report for"), { target: { value: "fund" } });
    expect((within(panel).getByRole("button", { name: "Download report" }) as HTMLButtonElement).disabled).toBe(true);
    await within(panel).findByRole("option", { name: "Alpha Growth" });
    fireEvent.change(within(panel).getByLabelText("Fund"), { target: { value: "1:1" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Download report" }));
    await waitFor(() => expect(downloadFile).toHaveBeenCalledTimes(1));
    const url = new URL(vi.mocked(downloadFile).mock.calls[0][0]);
    expect(url.pathname).toBe("/api/stewardship/voting/votes/report");
    expect([url.searchParams.get("format"), url.searchParams.get("fund"), url.searchParams.get("source")]).toEqual(["xlsx", "1:1", "vds"]);
    cleanup();
    renderAt("/proxybeacon/analytics?view=benchmark");
    await screen.findByText("Europe (ex-UK)");
    expect(screen.queryByRole("button", { name: "Excel report" })).toBeNull();
  });
});
