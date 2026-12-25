import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import * as client from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { VotingAnalytics } from "../src/features/stewardiq/voting/VotingAnalytics";
import { votingApi } from "../src/features/stewardiq/voting/api";
import { StewardIQList } from "../src/components/workbench/StewardIQList";
import { chart, toSaved } from "../src/features/stewardiq/voting/layouts";
import { PanelHost } from "./PanelHost";
import { cube, filedOnly, guidelines, line, repeats } from "./votingFixture";
import type { Cube } from "../src/features/stewardiq/voting/cube";

const OVERVIEW = [
  "Key figures", "How much we vote", "Proxy season", "How we voted", "Where we vote against management", "For and against by region", "Dissent by category and year",
  "Largest markets", "E, S and G", "Management and shareholder proposals", "Fund votes per year", "Our funds compared", "Repeat cases", "Who repeatedly breaches our guidelines", "Vote lines",
];

type Saved = { id: string; page: "overview"; title: string; widgets: ReturnType<typeof toSaved>[] };
let layouts: Saved[];
let address = "";
function Address() { address = useLocation().search; return null; }

beforeEach(() => {
  localStorage.clear();
  Element.prototype.scrollIntoView = vi.fn();
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
  layouts = [];
  let groups: { name: string; fund_ids: string[] }[] = [];
  vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines as never);
  vi.spyOn(votingApi, "repeats").mockResolvedValue(repeats);
  vi.spyOn(votingApi, "lines").mockResolvedValue({ total: 1, items: [line()] } as never);
  vi.spyOn(votingApi, "fundGroups").mockImplementation(async () => groups as never);
  vi.spyOn(votingApi, "saveFundGroup").mockImplementation(async (g) => (groups = [...groups, g]) as never);
  vi.spyOn(votingApi, "layouts").mockImplementation(async () => layouts.map((l) => ({ ...l, widgets: l.widgets.length })) as never);
  vi.spyOn(votingApi, "layout").mockImplementation(async (id) => layouts.find((l) => l.id === id) as never);
  vi.spyOn(votingApi, "saveLayout").mockImplementation(async (id, page, title, widgets) => { layouts = [...layouts.filter((l) => l.id !== id), { id, page: page as "overview", title, widgets: widgets.map(toSaved) }]; return undefined as never; });
  vi.spyOn(votingApi, "removeLayout").mockImplementation(async (id) => { layouts = layouts.filter((l) => l.id !== id); return undefined as never; });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

async function open(search = "", data: Cube = cube()) {
  vi.spyOn(votingApi, "cube").mockResolvedValue(data);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[`/${search}`]}><Address /><PanelHost><VotingAnalytics /></PanelHost></MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.queryByText("Loading votes…")).toBeNull());
}
const titles = () => screen.getAllByRole("region").map((r) => r.querySelector("h2")?.textContent).filter(Boolean);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
/** Chooses in the open menu. */
const choose = (name: string | RegExp, role = "menuitem") => fireEvent.click(screen.getByRole(role, { name }));
const region = (name: string) => screen.getAllByRole("region", { name }).find((r) => r.querySelector("h2"))!;
const figures = () => within(region("Key figures")).getAllByRole("definition").map((d) => d.textContent);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const options = (widget: string, choice: string) => { press(`Options of ${widget}`); choose(choice); };

describe("the Overview page", () => {
  it("opens the ready-made layout with charts", async () => {
    await open();
    expect(titles()).toEqual(OVERVIEW);
    expect(figures().slice(0, 4)).toEqual(["3", "12", "5", "41.7%"]);
    for (const name of OVERVIEW.slice(1, 14)) expect(region(name).querySelector(".wg-chart svg"), name).toBeTruthy();
    expect(within(region("Repeat cases")).getByText(/In 75% we voted against again, in 25% we no longer did/)).toBeTruthy();
    expect(within(region("Who repeatedly breaches our guidelines")).getByText("We voted against 1 company under the same guideline in at least two years.")).toBeTruthy();
  });

  it("says when there are no votes (AC-91)", async () => {
    await open("", cube({ meetings: [] }));
    expect(screen.getByText("No voting data is loaded.")).toBeTruthy();
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("shows the index fund when only its votes are loaded (AC-128)", async () => {
    await open("", filedOnly());
    expect(button("Votes of: MSCI World index fund")).toBeTruthy();
    expect(figures().slice(0, 3)).toEqual(["1", "3", "1"]);
    expect(within(region("Who repeatedly breaches our guidelines")).getByText("Repeated breaches are counted for our own votes only.")).toBeTruthy();
  });

  it("offers to try again when the votes do not load", async () => {
    vi.spyOn(votingApi, "cube").mockRejectedValue(new Error("down"));
    const queries = createQueryClient();
    queries.setDefaultOptions({ queries: { retry: false } });
    render(<QueryClientProvider client={queries}><MemoryRouter><VotingAnalytics /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("The votes could not be loaded.")).toBeTruthy();
    vi.mocked(votingApi.cube).mockResolvedValue(cube());
    press("Try again");
    await waitFor(() => expect(titles()).toEqual(OVERVIEW));
  });

  it("opens for a link to the old categories view (AC-89)", async () => {
    await open("?view=categories");
    expect(titles()).toEqual(OVERVIEW);
  });

  it("opens for a link to the old dashboards view and comes back to the same address (AC-89)", async () => {
    await open("?view=dashboards&year=2025");
    expect(button("Overview").getAttribute("aria-pressed")).toBe("true");
    press("Proposals");
    await waitFor(() => expect(address).toBe("?view=proposals"));
    press("Overview");
    await waitFor(() => expect(address).toBe("?view=dashboards&year=2025"));
  });
});

describe("filters", () => {
  it("filters every widget, keeps the choice in the address and removes it by its chip", async () => {
    await open();
    press("2025");
    await waitFor(() => expect(figures()[0]).toBe("2"));
    press("Filters");
    type("Vote cast", "against");
    await waitFor(() => expect(figures().slice(0, 2)).toEqual(["1", "3"]));
    expect(new URLSearchParams(address).getAll("vote")).toEqual(["against"]);
    press("Remove filter Against");
    await waitFor(() => expect(figures()[0]).toBe("2"));
    fireEvent.click(screen.getByLabelText("Against management only"));
    await waitFor(() => expect(figures().slice(0, 2)).toEqual(["1", "3"]));
    press("Clear all");
    await waitFor(() => expect(figures()[0]).toBe("2")); // the year stays
    press("All years");
    await waitFor(() => expect(figures()[0]).toBe("3"));
  });

  it("finds a company by name and clears all chips at once", async () => {
    await open();
    press("Filters");
    type("Companies", "zz");
    expect(screen.getByText("No company found.")).toBeTruthy();
    type("Companies", "bore");
    press("Borealis Inc");
    await waitFor(() => expect(figures().slice(0, 2)).toEqual(["1", "3"]));
    type("Companies", "DE0000000001");
    fireEvent.keyDown(screen.getByLabelText("Companies"), { key: "Enter" });
    await waitFor(() => expect(figures()[0]).toBe("3"));
    press("Clear filters");
    await waitFor(() => expect(address).toBe(""));
    press("Done");
    expect(screen.queryByLabelText("Vote cast")).toBeNull();
  });

  it("says when nothing passes", async () => {
    vi.mocked(votingApi.lines).mockResolvedValue({ total: 0, items: [] } as never);
    await open("?topic=AI governance&country=US");
    expect(screen.getAllByText("No votes in this selection.").length).toBeGreaterThan(5);
    expect(await screen.findByText("No repeat case in this selection.")).toBeTruthy();
    expect(screen.getByText(/^No company was voted against under the same guideline/)).toBeTruthy();
    expect(await screen.findByText("No vote in this selection.")).toBeTruthy();
  });

  it("chooses funds, a legal entity or the index fund, and saves a fund group", async () => {
    await open();
    press("Votes of: All own funds");
    choose("DAX ETF", "menuitemcheckbox");
    await waitFor(() => expect(figures()[0]).toBe("2"));
    expect(screen.getByRole("menuitemcheckbox", { name: "DAX ETF" }).getAttribute("aria-checked")).toBe("true");
    choose("Save the selection as fund group");
    type("Name of the group", " ");
    press("Save group");
    expect(screen.getByRole("alert").textContent).toBe("The group needs a name.");
    type("Name of the group", "Mine");
    press("Save group");
    expect(await screen.findByRole("button", { name: "Votes of: Mine" })).toBeTruthy();
    press("Votes of: Mine");
    choose("Save the selection as fund group");
    type("Name of the group", "Mine");
    press("Save group");
    expect(screen.getByRole("alert").textContent).toBe("A fund group with this name exists.");
    vi.mocked(votingApi.saveFundGroup).mockRejectedValueOnce(new Error("Not allowed"));
    type("Name of the group", "Other");
    press("Save group");
    expect(await screen.findByText("Not allowed")).toBeTruthy();
    press("Cancel");

    press("Votes of: Mine");
    choose(/^Beta/);
    expect(button("Votes of: Beta")).toBeTruthy();
    press("Votes of: Beta");
    choose(/^MSCI World index fund/);
    await waitFor(() => expect(figures().slice(0, 2)).toEqual(["1", "3"]));
    press("Votes of: MSCI World index fund");
    choose(/^Mine/);
    expect(button("Votes of: Mine")).toBeTruthy();
    press("Votes of: Mine");
    choose("World ETF", "menuitemcheckbox");
    choose("DAX ETF", "menuitemcheckbox");
    expect(button("Votes of: World ETF")).toBeTruthy();
    choose("DAX ETF", "menuitemcheckbox");
    expect(button("Votes of: 2 funds")).toBeTruthy();
    choose("All own funds");
    expect(button("Votes of: All own funds")).toBeTruthy();
  });
});

describe("widgets", () => {
  it("removes one and brings it back in its place", async () => {
    await open();
    options("Proxy season", "Remove");
    expect(titles()).toHaveLength(14);
    press("Undo");
    expect(titles()).toEqual(OVERVIEW);
  });

  it("does not bring a widget back into another layout", async () => {
    await open();
    options("Proxy season", "Remove");
    press("Layout: Overview");
    choose("E, S and G");
    press("Open without saving");
    await waitFor(() => expect(titles()).toContain("New topics on the agenda"));
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("duplicates, moves and widens from the menu", async () => {
    await open();
    options("Proxy season", "Move forward");
    expect(titles().slice(1, 3)).toEqual(["Proxy season", "How much we vote"]);
    options("Proxy season", "Move back");
    options("Proxy season", "Duplicate");
    expect(titles().slice(2, 4)).toEqual(["Proxy season", "Proxy season"]);
    options("How much we vote", "Full");
    expect(region("How much we vote").closest(".wg-cell")!.getAttribute("data-width")).toBe("6");
    fireEvent.keyDown(button("Move How we voted"), { key: "ArrowLeft" });
    expect(titles().slice(2, 5)).toEqual(["Proxy season", "How we voted", "Proxy season"]);
  });

  it("switches one widget or all of them to tables", async () => {
    await open();
    options("How much we vote", "Show as table");
    expect(within(region("How much we vote")).getByRole("row", { name: "2025 2 42.9%" })).toBeTruthy();
    fireEvent.click(within(region("Largest markets")).getByRole("button", { name: "Table" }));
    expect(within(region("Largest markets")).getByRole("row", { name: "Germany 2 9 5 55.6%" })).toBeTruthy();
    press("Tables");
    expect(document.querySelectorAll(".wg-chart")).toHaveLength(0);
    expect(within(region("Repeat cases")).getByRole("row", { name: /^Acme AG Elect Ann Lee Against Against 2$/ })).toBeTruthy();
    expect(within(region("Who repeatedly breaches our guidelines")).getByRole("row", { name: "Acme AG Board composition 1 1 2 2 of 2" })).toBeTruthy();
    press("Charts");
    expect(document.querySelectorAll(".wg-chart").length).toBeGreaterThan(10);
  });

  it("adds a widget whose title follows its settings until one is written", async () => {
    await open();
    fireEvent.click(screen.getAllByRole("button", { name: "+ Add widget" })[0]);
    expect(titles().at(-1)).toBe("Votes by sector");
    type("What to show", "region");
    expect(titles().at(-1)).toBe("Votes by region");
    type("Measure", "meetings");
    fireEvent.click(screen.getByLabelText("Against management, %"));
    expect(region("Meetings by region").querySelector(".wg-sub")?.textContent ?? region("Meetings by region").textContent).toContain("Several measures by region");
    fireEvent.click(screen.getByLabelText("Against management, %"));
    type("Split by", "year");
    type("Title", "Mine");
    type("What to show", "country");
    expect(titles().at(-1)).toBe("Mine");
    press("Donut");
    expect((button("Line") as HTMLButtonElement).title).toBe("For figures over time");
    type("What to show", "breaches");
    expect(within(region("Mine")).getByText(/We voted against 1 company/)).toBeTruthy();
    fireEvent.click(within(document.querySelector(".ctx-panel") as HTMLElement).getByRole("button", { name: "Remove" }));
    expect(titles()).toEqual(OVERVIEW);
  });

  it("hides key figures", async () => {
    await open();
    options("Key figures", "Edit widget");
    fireEvent.click(screen.getByLabelText("Meetings"));
    expect(figures()[0]).toBe("12");
    press("Done");
    expect(screen.queryByLabelText("Title")).toBeNull();
  });

  it("shows the published reason upright and a derived one in italics, and only votes against on request", async () => {
    vi.mocked(votingApi.lines).mockResolvedValue({ total: 300, items: [
      line({ rationale: "Lack of independence" }), line({ item_id: "i2", guidelines: [{ id: "board", expects: "Independence" }] as never }),
      line({ item_id: "i3", vote: null, against_management: false, meeting_date: null, description: null, categories: [] }),
      line({ item_id: "i4", rationale: "Against - 1.1.9. Too many seats.", guidelines: [{ id: "audit", section: "1.1.9", expects: "Time" }] as never }),
    ] } as never);
    await open();
    const lines = within(region("Vote lines"));
    expect((await lines.findByText("Lack of independence")).tagName).toBe("SPAN");
    const derived = lines.getByText("Board composition");
    const named = lines.getByTitle("Against - 1.1.9. Too many seats."); // the guideline by its name, the reason on hover
    expect([named.tagName, named.textContent]).toEqual(["SPAN", "audit"]);
    expect([derived.tagName, derived.title]).toEqual(["EM", "Derived from the type of item. Our guideline expects: Independence"]);
    expect(lines.getByText(/^The newest 4 of 300 vote lines/)).toBeTruthy();
    fireEvent.click(lines.getByRole("button", { name: "Against management" }));
    await waitFor(() => expect(vi.mocked(votingApi.lines).mock.lastCall![0]).toMatchObject({ against_only: true }));
  });

  it("says when the vote lines or the repeat cases do not load", async () => {
    const queries = createQueryClient();
    queries.setDefaultOptions({ queries: { retry: false } });
    vi.spyOn(votingApi, "cube").mockResolvedValue(cube());
    vi.mocked(votingApi.lines).mockRejectedValue(new Error("no lines"));
    vi.mocked(votingApi.repeats).mockRejectedValue(new Error("no repeats"));
    render(<QueryClientProvider client={queries}><MemoryRouter><VotingAnalytics /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("no lines")).toBeTruthy();
    expect(await screen.findByText("no repeats")).toBeTruthy();
  });
});

describe("layouts", () => {
  const saveAs = (name: string) => { press("Save"); type("Name of the layout", name); press("Save layout"); };

  it("saves a layout, opens it again and deletes it", async () => {
    await open();
    fireEvent.keyDown(button("Move Proxy season"), { key: "ArrowLeft" });
    press("Save");
    expect((screen.getByLabelText("Name of the layout") as HTMLInputElement).value).toBe("My overview");
    press("Save");
    saveAs("V");
    expect(await screen.findByText("Saved. Open it again from the layout menu.")).toBeTruthy();
    expect(button("Layout: V")).toBeTruthy();
    press("Layout: V");
    choose("Overview");
    await waitFor(() => expect(titles()).toEqual(OVERVIEW));
    press("Layout: Overview");
    choose("V");
    await waitFor(() => expect(titles()[1]).toBe("Proxy season"));
    press("Layout: V");
    choose("Delete this layout");
    press("Delete");
    expect(await screen.findByText("Layout deleted.")).toBeTruthy();
    expect(layouts).toEqual([]);
    expect(titles()).toEqual(OVERVIEW);
  });

  it("refuses a name that is taken, an empty name and an empty layout (AC-110)", async () => {
    layouts = [{ id: "1", page: "overview", title: "V", widgets: [] }, { id: "2", page: "overview", title: "W", widgets: [toSaved(chart("Only", "region", "ranking"))] }];
    await open("?layout=2");
    await waitFor(() => expect(titles()).toEqual(["Only"]));
    for (const name of ["V", "Overview"]) {
      saveAs(name);
      expect(screen.getByRole("alert").textContent).toBe("A layout with this name exists.");
      press("Save");
    }
    saveAs(" ");
    expect(screen.getByRole("alert").textContent).toBe("A layout needs a name.");
    press("Save");
    options("Only", "Remove");
    saveAs("W");
    expect(screen.getByRole("alert").textContent).toBe("Add a widget first.");
    expect(votingApi.saveLayout).not.toHaveBeenCalled();
  });

  it("says why saving or deleting did not work", async () => {
    layouts = [{ id: "2", page: "overview", title: "W", widgets: [toSaved(chart("Only", "region", "ranking"))] }];
    await open("?layout=2");
    await waitFor(() => expect(titles()).toEqual(["Only"]));
    vi.mocked(votingApi.saveLayout).mockRejectedValueOnce(new Error("Read only"));
    saveAs("W");
    expect(await screen.findByText("Read only")).toBeTruthy();
    press("Save");
    vi.mocked(votingApi.removeLayout).mockRejectedValueOnce(new Error("Still in use"));
    press("Layout: W");
    choose("Delete this layout");
    press("Delete");
    expect(await screen.findByText("Still in use")).toBeTruthy();
  });

  it("asks before it drops changes (AC-105)", async () => {
    await open();
    fireEvent.keyDown(button("Move Proxy season"), { key: "ArrowLeft" });
    press("Layout: Overview");
    choose("Governance dissent");
    expect(screen.getByRole("alertdialog", { name: "Open without saving?" })).toBeTruthy();
    press("Cancel");
    expect(titles()[1]).toBe("Proxy season");
    press("Layout: Overview");
    choose("New empty");
    press("Open without saving");
    expect(await screen.findByText("This layout is empty. Add the first widget; it starts as a chart.")).toBeTruthy();
  });

  it("opens the ready-made layout for a link whose layout is gone", async () => {
    await open("?layout=gone");
    expect(await screen.findByText("The layout in this link no longer exists. This is the ready-made one.")).toBeTruthy();
    expect(titles()).toEqual(OVERVIEW);
  });
});

describe("style and files", () => {
  it("keeps the palette and the values in the browser", async () => {
    await open();
    expect(within(region("How much we vote")).getAllByText("2").length).toBeGreaterThan(0);
    press("Style");
    choose("Newsprint");
    choose("Show values on charts", "menuitemcheckbox");
    expect(JSON.parse(localStorage.getItem("arp.votingStyle")!)).toEqual({ palette: "Newsprint", values: false });
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole("menu")).toBeNull();
    cleanup();
    localStorage.setItem("arp.votingStyle", "broken");
    await open();
    press("Style");
    const app = screen.getByRole("menuitem", { name: "App" });
    expect(app.getAttribute("aria-current")).toBe("true");
    fireEvent.keyDown(app, { key: "Escape" });
    await waitFor(() => expect(document.activeElement).toBe(button("Style")));
  });

  it("downloads the filtered votes and says when that fails", async () => {
    const download = vi.spyOn(client, "downloadFile").mockResolvedValue(undefined as never);
    await open("?year=2025");
    press("Export"); choose("Vote lines (Excel)");
    expect(screen.getByText(/^The file is being made/)).toBeTruthy();
    expect(download.mock.lastCall![0]).toMatch(/\/votes\/report\?format=xlsx&year=2025$/);
    expect(await screen.findByText("The file is saved.")).toBeTruthy();
    download.mockRejectedValueOnce(new Error("422: Too many rows"));
    press("Export"); choose("Vote lines (CSV)");
    expect(download.mock.lastCall![0]).toMatch(/\/votes\/export\?format=csv&year=2025$/);
    expect(await screen.findByText("Too many rows")).toBeTruthy();
  });
});

describe("StewardIQList", () => {
  it("lists the Proxy Desk views and picks Voting Analytics", () => {
    const onPick = vi.fn();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter><StewardIQList hash="#/proxybeacon/analytics" search="" onPick={onPick} /></MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.queryByText("Dashboards")).toBeNull();
    fireEvent.click(screen.getByText("Voting Analytics"));
    expect(onPick).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Collapse Proxy Desk views" }));
    expect(screen.getByRole("button", { name: "Expand Proxy Desk views" })).toBeTruthy();
  });
});
