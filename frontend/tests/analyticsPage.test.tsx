// @vitest-environment jsdom
// Portfolio Analytics (spec portfolios-workspace, slices 4 to 6), on the answers of the API for Fixture P.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";

const typed = vi.hoisted(() => ({ GET: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), POST: vi.fn(), DELETE: vi.fn() }));
const files = vi.hoisted(() => ({ downloadFile: vi.fn(), saveBlob: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: { listPortfolios: async () => NAMES }, API_BASE: "", ...files }));
vi.mock("../src/components/charts/chartPng", () => ({ widgetPng: async () => "data:image/png;base64,AA==" }));

import { AnalyticsPage } from "../src/features/data_hub/portfolios/AnalyticsPage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

const STORED = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8"));
const NAMES = [{ portfolio_id: "P0", name: "Empty Fund", tags: [] }, { portfolio_id: "P1", name: "Fund One", tags: [] }, { portfolio_id: "P2", name: "Fund Two", tags: [] }];
const P1 = { portfolio_id: "P1", name: "Fund One", legal_entity: "AM Deutschland GmbH", style: "passive", as_of: "2026-09-30", simulated: false, positions: STORED.positions.P1 };
const P2 = { ...P1, portfolio_id: "P2", name: "Fund Two", legal_entity: null, style: null, simulated: true, positions: STORED.positions.P2 };
const P0 = { ...P2, portfolio_id: "P0", name: "Empty Fund", as_of: null, simulated: false, positions: [] };

Element.prototype.scrollIntoView = () => {}; // jsdom has none

type Saved = { id: string; name: string; widgets: { title: string }[]; columns?: string[] };
let saved: Saved[] = [];
let positions: Record<string, unknown> = {};
const month = (as_of: string, financed_emissions_tco2e: number) => ({ as_of, financed_emissions_tco2e });
const histories: Record<string, unknown> = {
  P1: { portfolio_id: "P1", name: "Fund One", points: [month("2026-08-31", 6000), month("2026-09-30", 12500)] },
  P2: { portfolio_id: "P2", name: "Fund Two", points: [month("2026-09-30", 2000)] },
};
beforeEach(() => {
  saved = [];
  positions = { P0: { data: P0 }, P1: { data: P1 }, P2: { data: P2 } };
  typed.GET.mockImplementation(async (path: string, options: { params: { query: { portfolio_id: string } } }) =>
    path.includes("workspace") ? { data: saved } : path.includes("history") ? { data: [histories[options.params.query.portfolio_id]] } : path.includes("programmes") ? { data: { programmes: [] } } : path.includes("data-hub") ? { data: { states: [], values: [] } } : positions[options.params.query.portfolio_id]);
  typed.POST.mockImplementation(async (_: string, { body }: { body: { company_ids: string[] } }) => ({ data: { path: "u.json", company_count: body.company_ids.length, skipped: [] } }));
  typed.PUT.mockImplementation(async (_: string, { params, body }: { params: { path: { document_id: string } }; body: Omit<Saved, "id"> }) => {
    saved = [{ ...body, id: params.path.document_id }];
    return { data: saved[0] };
  });
  typed.PATCH.mockResolvedValue({ data: {} });
  typed.DELETE.mockImplementation(async () => { saved = []; return { data: {} }; });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); window.location.hash = ""; });

const sendUniverse = vi.fn();
/** The page with the right panel beside it, as the app shows them. */
function Shown({ id, view, compare = null }: { id: string; view?: string; compare?: string | null }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return (
    <PanelSelectionContext.Provider value={setPanel}>
      <AnalyticsPage portfolioId={id} view={view} compare={compare} onSendUniverse={sendUniverse} />
      <aside aria-label="Panel">{panel?.panes?.[0].content}</aside>
    </PanelSelectionContext.Provider>
  );
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const show = (id: string, view = "overview", compare: string | null = null) =>
  render(<QueryClientProvider client={client()}><Shown id={id} view={view} compare={compare} /></QueryClientProvider>);
const titles = () => screen.getAllByRole("region").map((r) => within(r).getByRole("heading").textContent);
const press = (name: string, where = screen as Pick<typeof screen, "getByRole">) => fireEvent.click(where.getByRole("button", { name }));
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const loaded = () => screen.findByText("Fund One", { selector: "option" }).then(() => screen.findAllByRole("region"));

describe("the Overview", () => {
  it("shows the key figures and the four widgets, each as a chart (AC-32, AC-34)", async () => {
    show("P1");
    await loaded();
    const figures = [...document.querySelectorAll(".key-figures dd")].map((d) => d.textContent);
    expect(figures).toEqual(["EUR 160.0m", "2", "4.00 of 10", "333.3 tCO2e/EUR m", "12,500 tCO2e", "93.8%"]);
    expect(titles()).toEqual(["Sector allocation", "Regional allocation", "Top holdings", "Largest financed emissions"]);
    for (const widget of screen.getAllByRole("region")) expect(widget.querySelector("svg")).toBeTruthy();
    expect(screen.getByText("AM Deutschland GmbH · Passive · Holdings of 30 Sep 2026")).toBeTruthy();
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
    expect(screen.getByText("Holdings of 30 Sep 2026")).toBeTruthy(); // P2 has no legal entity and no style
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
    const { unmount } = render(page);
    await loaded();
    fireEvent.keyDown(screen.getByRole("button", { name: "Move Regional allocation" }), { key: "ArrowLeft" });
    const choose = () => fireEvent.change(screen.getByLabelText("Dashboard"), { target: { value: "ready:Concentration" } });
    choose();
    expect(screen.getByRole("alertdialog", { name: "Discard the changes to Overview?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    unmount();
    render(page);
    await loaded();
    expect(titles()[0]).toBe("Regional allocation");
    expect(screen.getByText("Edited, not saved")).toBeTruthy();
    choose();
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(titles()[0]).toBe("Every position by weight");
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

const tableRows = (of: ReturnType<typeof within> | typeof screen = screen) => within(of.getByRole("table")).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
const choose = (label: string, value: string, where: Pick<typeof screen, "getByLabelText"> = screen) => fireEvent.change(where.getByLabelText(label), { target: { value } });

describe("a comparison", () => {
  it("shows both portfolios in the key figures and says that the volumes differ (AC-46)", async () => {
    show("P1", "overview", "P2");
    await screen.findByText("The volumes differ: EUR 160.0m and EUR 50.0m. Compare emissions per EUR m invested, not the totals.");
    const volume = screen.getByText("Volume").closest("div")!;
    expect([...volume.querySelectorAll("dd")].map((d) => d.textContent)).toEqual(["EUR 160.0m", "EUR 50.0m", "+220.0%"]);
    expect(screen.getByRole("link", { name: "Holdings" }).getAttribute("href")).toBe("#/portfolios/P1/holdings?compare=P2");
    press("Table", within(screen.getByRole("region", { name: "Sector allocation" })));
    expect(tableRows()[0]).toEqual(["Utilities", "62.5%", "40.0%", "+22.5 pp"]);
  });

  it("is chosen, swapped and ended in the address (AC-46, AC-48)", async () => {
    show("P1", "overview", "P2");
    await screen.findByText(/The volumes differ/);
    press("Swap");
    expect(window.location.hash).toBe("#/portfolios/P2/overview?compare=P1");
    choose("Compare with", "");
    expect(window.location.hash).toBe("#/portfolios/P1/overview");
    choose("Portfolio", "P2");
    expect(window.location.hash).toBe("#/portfolios/P2/overview");
  });

  it("leaves the first portfolio alone when the second cannot be loaded, until it can (AC-86)", async () => {
    positions.P2 = { error: "500: broken" };
    show("P1", "overview", "P2");
    expect((await screen.findByRole("alert")).textContent).toBe("The comparison with Fund Two could not be loaded. You see Fund One alone.");
    expect(document.querySelector(".key-figures dd")!.textContent).toBe("EUR 160.0m");
    positions.P2 = { data: P2 };
    press("Try again");
    expect(await screen.findByText(/The volumes differ/)).toBeTruthy();
  });

  it("says when there is nothing to compare", async () => {
    show("P1", "overview", "P0");
    expect(await screen.findByText("Empty Fund has no holdings yet, so there is nothing to compare. Load its holdings or pick another portfolio.")).toBeTruthy();
  });

  it("shows where the weights differ by sector and region", async () => {
    show("P1", "allocation", "P2");
    const map = within(await screen.findByRole("region", { name: "Sector by region, difference in weight" }));
    const heads = map.getAllByRole("columnheader").map((h) => h.textContent);
    const technology = within(map.getByRole("cell", { name: "Information Technology" }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);
    expect(technology[heads.indexOf("North America")]).toBe("−60.0");
    expect(technology[heads.indexOf("Europe ex UK")]).toBe("");
    press("Export", map);
    fireEvent.change(panel().getByLabelText("Format"), { target: { value: "csv" } });
    press("Create file", panel());
    await waitFor(() => expect(files.saveBlob).toHaveBeenCalled());
    const file: string = await files.saveBlob.mock.calls[0][0].text();
    expect(file.split(/\r?\n/).find((line) => line.startsWith("Information Technology"))!.split(",").map(Number)).toContain(-60);
  });

  it("holds the room of the comparison while another second portfolio loads", async () => {
    const queryClient = client();
    const page = (compare: string) => <QueryClientProvider client={queryClient}><Shown id="P1" view="overview" compare={compare} /></QueryClientProvider>;
    const { rerender } = render(page("P2"));
    await screen.findByText(/The volumes differ/);
    positions.all = new Promise(() => {}) as never;
    rerender(page("all"));
    expect(screen.getByText(/The volumes differ/)).toBeTruthy();
    expect(document.querySelector(".pf-page")!.getAttribute("aria-busy")).toBe("true");
    expect(screen.queryByText("Loading All portfolios…")).toBeNull();
  });
});

describe("the search of the Holdings in the address (nine-medium-ux-findings, slice 2)", () => {
  const Where = () => <output aria-label="address">{useLocation().search}</output>;
  const open = (search: string) => render(
    <QueryClientProvider client={client()}><MemoryRouter initialEntries={[`/portfolios/P1/holdings${search}`]}><Shown id="P1" view="holdings" /><Where /></MemoryRouter></QueryClientProvider>,
  );
  const address = () => screen.getByLabelText("address").textContent;

  it("fills the field from q and shows only the companies that match", async () => {
    open("?q=beta");
    await loaded();
    expect((screen.getByLabelText("Search") as HTMLInputElement).value).toBe("beta");
    expect(tableRows().map((r) => r[0])).toEqual(["Beta Steel"]);
  });

  it("writes the typed text into the address after a pause", async () => {
    open("");
    await loaded();
    choose("Search", "beta");
    await waitFor(() => expect(address()).toBe("?q=beta"));
  });

  it("is emptied by Show all, also in the address (AC-22)", async () => {
    open("?q=nothing");
    expect(await screen.findByText("No holdings match.")).toBeTruthy();
    press("Show all");
    expect((screen.getByLabelText("Search") as HTMLInputElement).value).toBe("");
    await waitFor(() => expect(address()).toBe(""));
  });
});

describe("the Holdings", () => {
  const holdings = async (compare: string | null = null) => {
    show("P1", "holdings", compare);
    await loaded();
  };

  it("are filtered; weights stay shares of the whole portfolio (AC-51)", async () => {
    await holdings();
    fireEvent.click(within(screen.getByRole("group", { name: "Sector" })).getByRole("button", { name: /^Materials/ }));
    expect(tableRows()).toEqual([["Beta Steel", "Materials", "France", "EUR 50.0m", "31.3%", "6.00", "200.0", "2,500 t"]]);
    choose("Search", "nothing");
    expect(screen.getByText("No holdings match.")).toBeTruthy();
  });

  it("count companies, not the cash row, in the title and in what the filters hide (AC-4)", async () => {
    await holdings();
    expect(screen.getByRole("region", { name: "Holdings, 2" })).toBeTruthy();
    expect(tableRows().map((r) => r[0])).toContain("Cash, funds and derivatives");
    expect(tableRows()).toHaveLength(3);
    fireEvent.click(within(screen.getByRole("group", { name: "Sector" })).getByRole("button", { name: /^Materials/ }));
    expect(screen.getByText("1 company is hidden by filters.")).toBeTruthy();
  });

  it("open from a group with its filter (AC-42)", async () => {
    show("P1", "allocation");
    await loaded();
    choose("Group by", "region");
    const widget = within(screen.getByRole("region", { name: "By region" }));
    press("Table", widget);
    fireEvent.click(widget.getByRole("button", { name: "Europe ex UK" }));
    expect(window.location.hash).toBe("#/portfolios/P1/holdings");
  });

  it("show a company in the panel with its facts and its holders (AC-52)", async () => {
    await holdings();
    fireEvent.click(screen.getByRole("button", { name: "Alpha Power" }));
    const fact = (label: string) => panel().getByText(label).nextElementSibling!.textContent;
    expect([fact("ESG score"), fact("Controversy level"), fact("Coal revenue"), fact("Social")]).toEqual(["3.00", "4", "10.0%", "–"]);
    await panel().findByText("Fund Two");
    expect([fact("Fund One"), fact("Fund Two")]).toEqual(["62.50%", "40.00%"]);
    expect(panel().getByRole("link", { name: "Open company page" }).getAttribute("href")).toBe(`#/companies/${P1.positions[0].company_id}`);
  });

  it("say in the panel only of a company with simulated values that they are simulated", async () => {
    const [first, ...rest] = P1.positions;
    positions.P1 = { data: { ...P1, simulated: true, positions: [{ ...first, simulated: true }, ...rest] } };
    await holdings();
    fireEvent.click(screen.getByRole("button", { name: "Alpha Power" }));
    expect(panel().getByText("ESG and climate values are simulated.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Beta Steel" }));
    expect(panel().queryByText("ESG and climate values are simulated.")).toBeNull();
  });

  it("take extra columns, and saved views of them (AC-53)", async () => {
    await holdings();
    press("Columns and views");
    fireEvent.click(panel().getByLabelText("Transition grade"));
    expect(tableRows()[0].at(-1)).toBe("D");
    choose("Save these columns as a view", "V 1", panel());
    press("Save view", panel());
    await panel().findByText("View saved. Everybody finds it here.");
    expect(saved[0]).toMatchObject({ name: "V 1", columns: ["transition_grade"] });
    press("Standard", panel());
    expect(tableRows()[0]).toHaveLength(8);
    press("V 1", panel());
    expect(tableRows()[0]).toHaveLength(9);
  });

  it("send a company that the registry does not know yet by its universe id", async () => {
    const [first, ...rest] = P1.positions;
    positions.P1 = { data: { ...P1, positions: [{ ...first, company_id: null, universe_keys: ["u1"] }, ...rest] } };
    await holdings();
    press("Send 2 companies to …");
    choose("To", "universe", panel());
    press("Send", panel());
    await panel().findByText("Saved 2 companies as a universe.");
    expect(typed.POST.mock.calls[0][1].body.company_ids).toContain("u1");
  });

  it("has no button with a zero when the filters leave no company (ten-small-ux-findings AC-40)", async () => {
    positions.P1 = { data: { ...P1, positions: P1.positions.filter((p: { key: string }) => p.key === "cash") } };
    await holdings();
    const send = screen.getByRole("button", { name: "Send companies to …" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Send 0/ })).toBeNull();
  });

  it("send the companies that the filters show (AC-54)", async () => {
    await holdings();
    expect(screen.getByRole("button", { name: "Send 2 companies to …" })).toBeTruthy(); // cash is no company
    fireEvent.click(within(screen.getByRole("group", { name: "Sector" })).getByRole("button", { name: /^Materials/ }));
    press("Send 1 company to …");
    choose("To", "universe", panel());
    choose("Name of the universe", "U 1", panel());
    press("Send", panel());
    await panel().findByText("Saved 1 company as a universe.");
    expect(typed.POST.mock.calls).toEqual([["/api/design-studio/universe", { body: { company_ids: [P1.positions[1].company_id], name: "U 1" } }]]);
    expect(sendUniverse).not.toHaveBeenCalled();
    choose("To", "argus", panel());
    press("Send", panel());
    await waitFor(() => expect(sendUniverse).toHaveBeenCalledWith("argus", "u.json"));
  });

  it("show 50 rows, then 100 more (AC-87)", async () => {
    const many = Array.from({ length: 160 }, (_, i) => ({ ...P1.positions[1], key: `k${i}`, name: `Company ${i}`, market_value_eur: 1000 + i }));
    positions.P1 = { data: { ...P1, positions: [...P1.positions, ...many] } };
    await holdings();
    expect(tableRows()).toHaveLength(50);
    press("Show 100 more");
    expect(tableRows()).toHaveLength(150);
    press("Show 13 more");
    expect(tableRows()).toHaveLength(163);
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

const region = (name: string | RegExp) => within(screen.getByRole("region", { name }));
const cells = (table: HTMLElement) => within(table).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
const asTable = (name: string) => {
  press("Table", region(name));
  return cells(region(name).getByRole("table"));
};
const text = () => document.querySelector(".wb-page")!.textContent!;

describe("the ESG view", () => {
  it("shows the scores, the criteria, the grades and the lowest scores (AC-58)", async () => {
    show("P1", "esg");
    await loaded();
    expect(asTable("Scores, weighted")[0]).toEqual(["ESG score", "4.00"]);
    expect(asTable("Exposure to ESG criteria")).toContainEqual(["Norms violations", "33.33%", "1"]);
    expect(asTable("Transition grade").map((r) => r[0])).toEqual(["Grade B", "Grade D"]);
    expect(asTable("Lowest ESG scores")).toEqual([["Alpha Power", "Utilities", "62.5%", "3.00"], ["Beta Steel", "Materials", "31.3%", "6.00"]]);
  });

  it("compares two portfolios, and gets its own titles back afterwards (AC-92)", async () => {
    const queryClient = client();
    const page = (compare: string | null) => <QueryClientProvider client={queryClient}><Shown id="P1" view="esg" compare={compare} /></QueryClientProvider>;
    const { rerender } = render(page("P2"));
    await screen.findByRole("region", { name: "Weight of the companies with the lowest ESG scores" });
    expect(asTable("Scores, weighted")[0]).toEqual(["ESG score", "4.00", "6.00", "−2.00"]);
    // small weights differ in the second decimal
    expect(within(screen.getByRole("region", { name: "Weight of the companies with the lowest ESG scores" })).getByText("62.50%")).toBeTruthy();
    expect(asTable("Weight of the companies with the lowest ESG scores")[0]).toEqual(["Alpha Power", "Utilities", "3.00", "62.5%", "40.0%", "+22.5 pp"]);
    rerender(page(null));
    expect(titles()).toEqual(["Scores, weighted", "Exposure to ESG criteria", "Transition grade", "Lowest ESG scores"]);
  });
});

describe("the Financed emissions view", () => {
  it("says what the figures are made of, with or without Scope 3 (AC-55)", async () => {
    show("P1", "emissions");
    await loaded();
    expect(text()).toContain("12,500 tCO2e in total, 83.3 tCO2e per EUR m invested. Holdings without data are left out, not counted as zero (1).");
    choose("Scopes", "123");
    expect(text()).toContain("45,000 tCO2e in total");
    expect(text()).toContain("Financed emissions include Scope 3");
    expect(cells(region("By company").getByRole("table"))[0]).toEqual(["Alpha Power", "Utilities", "EUR 100.0m", "400.0", "40,000 t", "88.89%"]);
  });

  it("shows the months, or why there is no line yet (AC-56, AC-57)", async () => {
    const { unmount } = show("P1", "emissions");
    await loaded();
    await waitFor(() => expect(region("Over time").getByRole("button", { name: "Table" })).toBeTruthy());
    expect(asTable("Over time")).toEqual([["Fund One", "6,000", "12,500"]]);
    expect(region("Over time").getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Portfolio", "2026-08", "2026-09"]);
    press("Edit", region("Over time"));
    expect(["Bars", "Donut"].map((name) => (panel().getByRole("button", { name }) as HTMLButtonElement).disabled)).toEqual([false, true]);
    unmount();
    show("P2", "emissions");
    await screen.findByText("Only one month is loaded. The line appears from the second month on.");
  });

  it("names the portfolio without a line in a comparison", async () => {
    show("P1", "emissions", "P2");
    await screen.findByText("Only one month is loaded for Fund Two.");
    expect(titles().at(-1)).toBe("Which companies make the difference");
    expect(text()).toContain("83.3 against 100.0 tCO2e per EUR m invested.");
  });
});

describe("the Exclusions view", () => {
  const exclusions = async (id = "P1", compare: string | null = null) => {
    const page = show(id, "exclusions", compare);
    await screen.findByRole("heading", { name: "Exclusion rules" });
    if (compare) await screen.findByText(/^Third line/);
    return page;
  };
  const effect = () => cells(region(/of the portfolio$/).getByRole("table"));
  const excluded = () => cells(region("Excluded companies").getByRole("table")).map((r) => r.slice(0, 2));
  const add = (criterion: string, value?: string) => {
    choose("Exclude by", criterion);
    if (value !== undefined) choose("Value", value);
    press("Add rule");
  };

  it("starts with the standard rules (AC-88)", async () => {
    await exclusions();
    expect((screen.getByLabelText("Rule set") as HTMLSelectElement).value).toBe("Standard exclusions");
    expect(excluded()).toEqual([["Alpha Power", "Coal revenue above 5%, ESG score below 4"], ["Beta Steel", "Norms violation"]]);
  });

  it("is no company that a rule takes out, but its weight counts (AC-64)", async () => {
    await exclusions();
    choose("Rule set", "No rules");
    choose("Exclude by", "company");
    choose("Value", "00000000-0000-0000-0000-000000000002");
    press("Add rule");
    choose("Value", "cash");
    press("Add rule");
    expect(screen.getByRole("heading", { name: "1 company out, 37.50% of the portfolio" })).toBeTruthy();
  });

  it("shows what a rule does to the figures, beside an unchanged second portfolio (AC-59, AC-90)", async () => {
    await exclusions("P1", "P2");
    choose("Rule set", "No rules");
    add("coal_above", "5");
    expect(screen.getByRole("heading", { name: "1 company out, 62.50% of the portfolio" })).toBeTruthy();
    expect(effect().slice(0, 4)).toEqual([
      ["Holdings", "2", "1", "−50.0%", "2"],
      ["ESG score", "4.00", "6.00", "+50.0%", "6.00"],
      ["WACI (tCO2e/EUR m)", "333.3", "200.0", "−40.0%", "166.0"],
      ["Financed emissions (tCO2e)", "12,500", "6,667", "−46.7%", "2,000"],
    ]);
    expect(text()).toContain("(active share): 62.50%. Volume stays at EUR 160.0m. The rules apply to Fund One only, Fund Two stays as it is.");
    expect(asTable("Sector weights before and after")[0]).toEqual(["Materials", "31.3%", "83.3%", "0.0%"]);
  });

  it("says when nothing is left (AC-63)", async () => {
    await exclusions();
    choose("Rule set", "No rules");
    add("region", "Europe ex UK");
    add("region", "Not linked");
    expect(text()).toContain("Nothing is left. Turn off a rule to see the effect.");
    expect(text()).not.toMatch(/NaN|Infinity/);
    fireEvent.click(screen.getByLabelText(/^Region: Not linked/));
    expect(text()).toContain("2 companies out, 93.75% of the portfolio");
  });

  it("saves the active rules, and they stay in this tab (AC-64)", async () => {
    const { unmount } = await exclusions();
    add("country", "France");
    fireEvent.click(screen.getByLabelText(/^Norms violation/));
    press("Save rule set");
    choose("Name", "R 1", panel());
    press("Save", panel());
    await panel().findByText('Saved as "R 1". You can pick it under Rule set.');
    expect(saved[0]).toMatchObject({ name: "R 1", redistribute: "all", rules: [{ criterion: "coal_above", value: 5 }, { criterion: "esg_below", value: 4 }, { criterion: "country", value: "France" }] });
    unmount();
    await exclusions();
    await waitFor(() => expect((screen.getByLabelText("Rule set") as HTMLSelectElement).value).toBe("R 1"));
    expect(excluded().map((r) => r[0])).toEqual(["Alpha Power", "Beta Steel"]);
  });

  it("does not take the name of a ready-made set", async () => {
    await exclusions();
    press("Save rule set");
    choose("Name", "Fossil fuels", panel());
    expect(panel().getByRole("alert").textContent).toContain("A ready-made rule set has this name.");
    expect((panel().getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("takes a company from the panel (AC-89)", async () => {
    const { unmount } = show("P1", "holdings");
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Power" }));
    press("Exclude in simulation", panel());
    expect(window.location.hash).toBe("#/portfolios/P1/exclusions");
    unmount();
    await exclusions();
    expect(excluded()[0]).toEqual(["Alpha Power", "Coal revenue above 5%, ESG score below 4, Alpha Power"]);
  });
});

describe("the cash row (ten-small-ux-findings)", () => {
  it("can be opened and taken out in the simulation (AC-67)", async () => {
    show("P1", "holdings");
    fireEvent.click(await screen.findByRole("button", { name: "Cash, funds and derivatives" }));
    expect(panel().getByRole("button", { name: "Exclude in simulation" })).toBeTruthy();
  });
});

describe("without figures", () => {
  it("offers to load holdings into an empty portfolio (AC-45)", async () => {
    show("P0");
    expect(await screen.findByText(/This portfolio has no holdings yet\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Load holdings" }).getAttribute("href")).toBe("#/feeds/load/holdings");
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
