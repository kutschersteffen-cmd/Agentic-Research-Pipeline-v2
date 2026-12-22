import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { StatsTable } from "../src/features/stewardiq/proxybeacon/StatsTable";
import { Dashboards } from "../src/features/stewardiq/proxybeacon/Dashboards";
import { dashboardsApi, downloadExport, widgetRows, type Widget } from "../src/features/stewardiq/proxybeacon/dashboards";
import { votingStatsApi } from "../src/features/stewardiq/proxybeacon/votingStats";

vi.mock("../src/features/stewardiq/proxybeacon/dashboards", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/features/stewardiq/proxybeacon/dashboards")>()),
  widgetRows: vi.fn(),
  downloadExport: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.mocked(widgetRows).mockReset();
  vi.mocked(downloadExport).mockReset();
});

const fig = { meetings: 2, items: 5, voted: 5, against_management: 2, against_pct: 40 };
const NONE = { year: [], company: [], category: [], country: [], region: [], sector: [], source: [], proponent: [], fund: [], legal_entity: [], against_only: false, q: null };
const widget = (title: string, patch: Partial<Widget> = {}): Widget => ({ title, group_by: "year", measure: "items", chart: "table", filters: NONE, ...patch });

function open(widgets: Widget[], onError = vi.fn()) {
  vi.spyOn(votingStatsApi, "stats").mockResolvedValue({ totals: { ...fig }, rows: [{ key: "2025", ...fig }] });
  vi.spyOn(votingStatsApi, "funds").mockResolvedValue([{ fund_id: "1:1", name: "Alpha Growth", legal_entity: "Alpha AM" }] as never);
  vi.mocked(widgetRows).mockResolvedValue([{ key: "2025", key2: "Europe", ...fig }]);
  vi.spyOn(dashboardsApi, "list").mockResolvedValue([{ id: "d1", title: "T1", widgets: widgets.length }]);
  vi.spyOn(dashboardsApi, "get").mockResolvedValue({ id: "d1", title: "T1", widgets });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={["/?id=d1"]}><Dashboards onError={onError} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return onError;
}
const names = () => screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"));

describe("StatsTable", () => {
  it("names a second group, picks a row and says when there is nothing", () => {
    const pick = vi.fn();
    const { rerender } = render(<StatsTable title="Year" title2="Region" rows={[{ key: "2025", key2: "Europe", ...fig }]} onPick={pick} />);
    expect(screen.getByText("Europe")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2025" }));
    expect(pick).toHaveBeenCalledWith("2025");
    rerender(<StatsTable title="Year" rows={[]} />);
    expect(screen.getByText("Nothing to show.")).toBeTruthy();
  });
});

describe("Dashboards", () => {
  it("moves a widget down and up, and the first and last cannot move further", async () => {
    open([widget("W1"), widget("W2"), widget("W3")]);
    await screen.findByRole("region", { name: "W3" });
    expect((screen.getByRole("button", { name: "Move W1 up" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Move W3 down" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Move W1 down" }));
    expect(names()).toEqual(["W2", "W1", "W3"]);
    fireEvent.click(screen.getByRole("button", { name: "Move W1 up" }));
    expect(names()).toEqual(["W1", "W2", "W3"]);
  });

  it("edits a widget and shows a chart widget as a table on request", async () => {
    open([widget("W1", { chart: "bar", then_by: "region" })]);
    const card = await screen.findByRole("region", { name: "W1" });
    await within(card).findByRole("img");
    fireEvent.click(within(card).getByRole("button", { name: "Table" }));
    expect(within(card).getByRole("table")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Widget" });
    fireEvent.change(within(form).getByLabelText("Widget title"), { target: { value: "Renamed" } });
    fireEvent.change(within(form).getByLabelText("Year"), { target: { value: "2025" } });
    fireEvent.change(within(form).getByLabelText("Fund"), { target: { value: "1:1" } });
    fireEvent.change(within(form).getByLabelText("Legal entity"), { target: { value: "Alpha AM" } });
    fireEvent.click(within(form).getByLabelText("Against management only"));
    fireEvent.click(within(form).getByRole("button", { name: "Update widget" }));
    expect(names()).toEqual(["Renamed"]);
  });

  it("starts a new dashboard, then deletes it without asking the server", async () => {
    open([]);
    const remove = vi.spyOn(dashboardsApi, "remove").mockResolvedValue(undefined as never);
    fireEvent.click(await screen.findByRole("button", { name: "+ New dashboard" }));
    expect(await screen.findByText("No widgets yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete dashboard" }));
    await waitFor(() => expect(screen.queryByText("No widgets yet.")).toBeNull());
    expect(remove).not.toHaveBeenCalled();
  });

  it("deletes a saved dashboard on the server", async () => {
    open([widget("W1")]);
    const remove = vi.spyOn(dashboardsApi, "remove").mockResolvedValue(undefined as never);
    await screen.findByRole("region", { name: "W1" });
    fireEvent.click(screen.getByRole("button", { name: "Delete dashboard" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("d1"));
  });

  it("reports a failed export through onError", async () => {
    const onError = open([widget("W1")]);
    vi.mocked(downloadExport).mockRejectedValue(new Error("422: Too many widgets"));
    const card = await screen.findByRole("region", { name: "W1" });
    fireEvent.click(within(within(card).getByRole("group", { name: "Export W1" })).getByRole("button", { name: "PDF" }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith("422: Too many widgets"));
  });
});
