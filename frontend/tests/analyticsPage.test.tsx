// @vitest-environment jsdom
// Portfolio Analytics (spec portfolios-workspace, slice 4), on the answers of the API for Fixture P.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() }));
const files = vi.hoisted(() => ({ downloadFile: vi.fn(), saveBlob: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: { listPortfolios: async () => NAMES }, API_BASE: "", ...files }));
vi.mock("../src/components/charts/chartPng", () => ({ widgetPng: async () => "data:image/png;base64,AA==" }));

import { AnalyticsPage } from "../src/features/data_hub/portfolios/AnalyticsPage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

const STORED = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8"));
const NAMES = [{ portfolio_id: "P0", name: "Empty Fund", tags: [] }, { portfolio_id: "P1", name: "Fund One", tags: [] }, { portfolio_id: "P2", name: "Fund Two", tags: [] }];
const P1 = { portfolio_id: "P1", name: "Fund One", legal_entity: "AM Deutschland GmbH", style: "passive", as_of: "2026-09-30", simulated: false, positions: STORED.positions.P1 };
const P2 = { ...P1, portfolio_id: "P2", name: "Fund Two", legal_entity: null, style: null, simulated: true, positions: STORED.positions.P2 };
const P0 = { ...P2, portfolio_id: "P0", name: "Empty Fund", as_of: null, simulated: false, positions: [] };

Element.prototype.scrollIntoView = () => {}; // jsdom has none

type Saved = { id: string; name: string; widgets: { title: string }[] };
let saved: Saved[] = [];
let positions: Record<string, unknown> = {};
beforeEach(() => {
  saved = [];
  positions = { P0: { data: P0 }, P1: { data: P1 }, P2: { data: P2 } };
  typed.GET.mockImplementation(async (path: string, options: { params: { query: { portfolio_id: string } } }) =>
    path.includes("workspace") ? { data: saved } : positions[options.params.query.portfolio_id]);
  typed.PUT.mockImplementation(async (_: string, { params, body }: { params: { path: { document_id: string } }; body: Omit<Saved, "id"> }) => {
    saved = [{ ...body, id: params.path.document_id }];
    return { data: saved[0] };
  });
  typed.PATCH.mockResolvedValue({ data: {} });
  typed.DELETE.mockImplementation(async () => { saved = []; return { data: {} }; });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); window.location.hash = ""; });

/** The page with the right panel beside it, as the app shows them. */
function Shown({ id, view }: { id: string; view?: string }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return (
    <PanelSelectionContext.Provider value={setPanel}>
      <AnalyticsPage portfolioId={id} view={view} />
      <aside aria-label="Panel">{panel?.panes?.[0].content}</aside>
    </PanelSelectionContext.Provider>
  );
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const show = (id: string, view = "overview") => render(<QueryClientProvider client={client()}><Shown id={id} view={view} /></QueryClientProvider>);
const titles = () => screen.getAllByRole("region").map((r) => within(r).getByRole("heading").textContent);
const press = (name: string, where = screen as Pick<typeof screen, "getByRole">) => fireEvent.click(where.getByRole("button", { name }));
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const loaded = () => screen.findByText("Fund One", { selector: "option" }).then(() => screen.findAllByRole("region"));

describe("the Overview", () => {
  it("shows the key figures and the four widgets, each as a chart (AC-32, AC-34)", async () => {
    show("P1");
    await loaded();
    const figures = [...document.querySelectorAll(".key-figures dd")].map((d) => d.textContent);
    expect(figures).toEqual(["EUR 160.0m", "3", "4.00 of 10", "333.3 tCO2e/EUR m", "12,500 tCO2e", "93.8%"]);
    expect(titles()).toEqual(["Sector allocation", "Regional allocation", "Top holdings", "Largest financed emissions"]);
    for (const widget of screen.getAllByRole("region")) expect(widget.querySelector("svg")).toBeTruthy();
    expect(screen.getByText("AM Deutschland GmbH · Passive · holdings as of 2026-09-30")).toBeTruthy();
    expect(screen.queryByText("ESG and climate values are simulated.")).toBeNull();
  });

  it("shows a widget as a table (AC-35)", async () => {
    show("P1");
    await loaded();
    press("Table", within(screen.getByRole("region", { name: "Sector allocation" })));
    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell").slice(0, 2).map((c) => c.textContent)))
      .toEqual([["Utilities", "62.5%"], ["Materials", "31.3%"], ["Cash and other", "6.3%"]]);
  });

  it("shows a dash, not 0, for emissions nobody measured", async () => {
    positions.P1 = { data: { ...P1, positions: P1.positions.map((p: object) => ({ ...p, intensity: null, financed_12: null, financed_3: null })) } };
    show("P1");
    await loaded();
    const figure = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling!.textContent;
    expect([figure("WACI"), figure("Financed emissions")]).toEqual(["–", "–"]);
    const widget = screen.getByRole("region", { name: "Largest financed emissions" });
    press("Table", within(widget));
    expect(within(widget).queryByRole("cell", { name: /^0/ })).toBeNull();
  });

  it("replaces an address without a view by the Overview", () => {
    window.location.hash = "#/portfolios/P1";
    show("P1", "nonsense");
    expect(window.location.hash).toBe("#/portfolios/P1/overview");
  });

  it("keeps the open dashboard when another portfolio is chosen", async () => {
    const queryClient = client();
    const page = (id: string) => <QueryClientProvider client={queryClient}><Shown id={id} view="overview" /></QueryClientProvider>;
    const { rerender } = render(page("P1"));
    await loaded();
    fireEvent.change(screen.getByLabelText("Dashboard"), { target: { value: "ready:Concentration" } });
    fireEvent.change(screen.getByLabelText("Portfolio"), { target: { value: "P2" } });
    expect(window.location.hash).toBe("#/portfolios/P2/overview");
    rerender(page("P2"));
    expect(await screen.findByText("ESG and climate values are simulated.")).toBeTruthy();
    expect(titles()[0]).toBe("Every position by weight");
  });
});

describe("dashboards", () => {
  it("saves a new order under a name of its own; the ready-made one stays (AC-36, AC-40)", async () => {
    show("P1");
    await loaded();
    const grip = screen.getByRole("button", { name: "Move Top holdings" });
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    expect(screen.getByText("Edited, not saved")).toBeTruthy();
    press("Save");
    expect((panel().getByLabelText("Name of the dashboard") as HTMLInputElement).value).toBe("My overview");
    press("Save dashboard", panel());
    expect(await panel().findByText('Saved as "My overview". You find it under My dashboards.')).toBeTruthy();
    expect(saved[0].widgets.map((w) => w.title)[0]).toBe("Top holdings");
    expect(screen.queryByText("Edited, not saved")).toBeNull();
    fireEvent.change(screen.getByLabelText("Dashboard"), { target: { value: "ready:Overview" } });
    expect(titles()).toEqual(["Sector allocation", "Regional allocation", "Top holdings", "Largest financed emissions"]);
  });

  it("asks before it drops changes, and keeps them while the person is on another page", async () => {
    const queryClient = client();
    const page = <QueryClientProvider client={queryClient}><Shown id="P1" view="overview" /></QueryClientProvider>;
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const { unmount } = render(page);
    await loaded();
    fireEvent.keyDown(screen.getByRole("button", { name: "Move Regional allocation" }), { key: "ArrowLeft" });
    const choose = () => fireEvent.change(screen.getByLabelText("Dashboard"), { target: { value: "ready:Concentration" } });
    choose();
    expect(confirm).toHaveBeenCalledWith("Discard the changes to Overview?");
    unmount();
    render(page);
    await loaded();
    expect(titles()[0]).toBe("Regional allocation");
    expect(screen.getByText("Edited, not saved")).toBeTruthy();
    confirm.mockReturnValue(true);
    choose();
    expect(titles()[0]).toBe("Every position by weight");
    confirm.mockRestore();
  });

  it("refuses the name of a ready-made dashboard and replaces a saved one of the same name", async () => {
    saved = [{ id: "x1", name: "Mine", widgets: [] }];
    show("P1");
    await loaded();
    press("Save");
    const name = panel().getByLabelText("Name of the dashboard");
    fireEvent.change(name, { target: { value: "Concentration" } });
    expect((panel().getByRole("button", { name: "Save dashboard" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(name, { target: { value: "Mine" } });
    expect(panel().getByText('This replaces the saved dashboard "Mine".')).toBeTruthy();
    press("Save dashboard", panel());
    await waitFor(() => expect(typed.PUT).toHaveBeenCalled());
    expect(saved[0].id).toBe("x1");
  });

  it("asks before it deletes a dashboard", async () => {
    saved = [{ id: "x1", name: "Mine", widgets: [] }];
    show("P1");
    await loaded();
    await screen.findByRole("option", { name: "Mine" });
    fireEvent.change(screen.getByLabelText("Dashboard"), { target: { value: "own:x1" } });
    expect(screen.getByText(/This dashboard is empty/)).toBeTruthy();
    press("Save");
    press("Delete this dashboard", panel());
    expect(typed.DELETE).not.toHaveBeenCalled();
    press("Delete", panel());
    await waitFor(() => expect(titles()).toHaveLength(4));
    expect(typed.DELETE).toHaveBeenCalledTimes(1);
  });

  it("adds a widget and sets it up in the panel (AC-39)", async () => {
    show("P1");
    await loaded();
    press("+ Add widget");
    fireEvent.change(panel().getByLabelText("What to show"), { target: { value: "country" } });
    fireEvent.change(panel().getByLabelText("Title"), { target: { value: "T 1" } });
    press("Table", panel());
    const widget = screen.getByRole("region", { name: "T 1" });
    expect(within(widget).getByRole("cell", { name: "Germany" }).closest("tr")!.textContent).toContain("62.5%");
    press("Duplicate", panel());
    expect(titles().slice(4)).toEqual(["T 1", "T 1"]);
    press("Remove", panel());
    expect(titles()).toHaveLength(5);
  });
});

describe("Sectors & regions", () => {
  it("groups both widgets anew and keeps their order in the browser (AC-85)", async () => {
    show("P1", "allocation");
    await loaded();
    expect(titles()).toEqual(["By sector", "Sector by region"]);
    fireEvent.keyDown(screen.getByRole("button", { name: "Move Sector by region" }), { key: "ArrowLeft" });
    expect(titles()).toEqual(["Sector by region", "By sector"]);
    cleanup();
    show("P1", "allocation");
    await loaded();
    expect(titles()).toEqual(["Sector by region", "By sector"]);
    fireEvent.change(screen.getByLabelText("Group by"), { target: { value: "country" } });
    expect(screen.getByRole("region", { name: "By country" })).toBeTruthy();
  });
});

describe("the buttons of the page", () => {
  it("creates an Excel file of one widget (AC-43)", async () => {
    show("P1");
    await loaded();
    press("Export", within(screen.getByRole("region", { name: "Sector allocation" })));
    press("Create file", panel());
    await panel().findByText("The file is ready. You find it in your downloads.");
    const [url, , body] = files.downloadFile.mock.calls[0];
    expect(url).toBe("/api/portfolio/export/xlsx");
    expect(body.widgets).toHaveLength(1);
    expect(body.widgets[0].rows).toHaveLength(3);
    expect(body.widgets[0].png).toMatch(/^data:image\/png/);
  });

  it("changes the details (AC-44)", async () => {
    show("P1");
    await loaded();
    press("Edit details");
    fireEvent.change(panel().getByLabelText("Legal entity"), { target: { value: "AM X" } });
    press("Save", panel());
    expect(await panel().findByText("Saved.")).toBeTruthy();
    expect(typed.PATCH.mock.calls[0][1].body).toEqual({ name: "Fund One", legal_entity: "AM X", style: "passive" });
  });

  it("keeps palette and values in the browser (AC-41)", async () => {
    show("P1");
    await loaded();
    press("Style");
    press("Forest Ochre", panel());
    fireEvent.click(panel().getByLabelText("Show values on charts"));
    cleanup();
    show("P1");
    await loaded();
    press("Style");
    expect(panel().getByRole("button", { name: "Forest Ochre" }).getAttribute("aria-pressed")).toBe("true");
    expect((panel().getByLabelText("Show values on charts") as HTMLInputElement).checked).toBe(false);
  });
});

describe("without figures", () => {
  it("offers to load holdings into an empty portfolio (AC-45)", async () => {
    show("P0");
    expect(await screen.findByText(/This portfolio has no holdings yet\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Load holdings" }).getAttribute("href")).toBe("#/portfolios/load");
  });

  it("says that holdings access is missing and shows no figure (AC-82)", async () => {
    positions.P1 = { error: "403: Requires role 'holdings_reader'" };
    show("P1");
    expect((await screen.findByRole("alert")).textContent).toBe("Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.");
    expect(document.body.textContent).not.toMatch(/EUR|Volume/);
  });

  it("offers a second try after a failure and keeps the choice of the portfolio", async () => {
    positions.P1 = { error: "500: broken" };
    show("P1");
    const again = await screen.findByRole("button", { name: "Try again" });
    expect(screen.getByLabelText("Portfolio")).toBeTruthy();
    positions.P1 = { data: P1 };
    fireEvent.click(again);
    expect(await loaded()).toHaveLength(4);
  });
});
