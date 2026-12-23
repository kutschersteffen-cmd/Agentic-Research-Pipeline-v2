import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { VotingAnalytics } from "../src/features/stewardiq/voting/VotingAnalytics";
import { votingApi, type Line } from "../src/features/stewardiq/voting/api";
import { benchmarkOf, comparingOf, sharesByYear } from "../src/features/stewardiq/voting/benchmark";
import { narrowed, votesOf, type Cube } from "../src/features/stewardiq/voting/cube";
import { PanelHost } from "./PanelHost";
import { KINDS, cube, filedOnly, guidelines, line, repeats } from "./votingFixture";

/** The pages Proposals and Benchmark, and the way from a chart to the proposals behind it. */

const { for: FOR, against: AGAINST, shareholderAgainst: TOPIC } = KINDS;
const company = (isin: string | null, name: string, sector: string) => ({ isin, name, names: [name], sector });
const DATA = cube({
  companies: [company("US1", "Zinc Corp", "Materials"), company("DE1", "alpha AG", "Utilities"), company(null, "No Isin", "Energy"), company("US2", "Tiny", "Energy")],
  meetings: [
    ["vds", "2024-05-01", 0, "US", "North America", "Annual", [0], [FOR, 6, AGAINST, 4]],
    ["npx_urth_demo", "2024-05-01", 0, "US", "Filed region", "Annual", [], [FOR, 9, AGAINST, 1]],
    ["vds", "2025-05-02", 1, "DE", "Europe (ex-UK)", "Annual", [0], [FOR, 9, TOPIC, 1]],
    ["npx_urth_demo", "2025-05-02", 1, "DE", "Europe (ex-UK)", "Annual", [], [FOR, 10]],
    ["vds", "2025-06-01", 1, "DE", "Europe (ex-UK)", "Special", [0], [AGAINST, 10]], // the index fund did not vote here
    ["npx_urth_demo", "2025-07-01", 0, "US", "North America", "Special", [], [AGAINST, 50]], // we did not vote here
    ["vds", "2025-08-01", 2, "US", "North America", "Annual", [0], [AGAINST, 10]], // no ISIN: cannot be matched
    ["npx_urth_demo", "2025-08-01", 2, "US", "North America", "Annual", [], [FOR, 10]],
    ["vds", "2025-09-01", 3, "US", "North America", "Annual", [0], [AGAINST, 7]], // fewer than eight items
    ["npx_urth_demo", "2025-09-01", 3, "US", "North America", "Annual", [], [FOR, 7]],
  ] as Cube["meetings"],
});

describe("the comparison", () => {
  const votes = votesOf(DATA);

  it("takes only the meetings where both voted: the same ISIN on the same date", () => {
    const found = benchmarkOf(votes, {}, { with: "filed", by: "region" });
    expect([found.meetings, found.ours.items, found.ours.against]).toEqual([3, 27, 12]);
    expect(found.other).toBeCloseTo(100 / 27);
    // the filed votes count in the region our data gives the meeting, and the widest gap comes first
    expect(found.rows.map((r) => [r.key, r.items, Math.round(r.gap)])).toEqual([["North America", 17, 59], ["Europe (ex-UK)", 10, 10]]);
  });

  it("leaves out groups with too few of our items", () => {
    const keys = (by: "company" | "country" | "topic", own = false) => benchmarkOf(votes, {}, { with: own ? "own" : "filed", by }).rows.map((r) => r.key);
    expect(keys("company")).toEqual(["US1", "DE1"]);
    expect([keys("country"), keys("country", true), keys("topic")]).toEqual([[], [], []]);
  });

  it("sets our own votes against the average of all of them in the period", () => {
    const found = benchmarkOf(votes, { region: ["Europe (ex-UK)"], year: ["2025"] }, { with: "own", by: "sector" });
    expect([found.meetings, found.other]).toEqual([2, (100 * 28) / 37]);
    expect(found.rows).toMatchObject([{ key: "Utilities", items: 20, ours: 55 }]);
  });

  it("goes year by year whichever year is chosen", () => {
    expect(sharesByYear(votes, { region: ["North America"], year: ["2024"] }, { with: "filed", by: "region" })).toEqual([
      { year: "2024", items: 10, ours: 40, other: 10 }, { year: "2025", items: 7, ours: 100, other: 0 },
    ]);
  });

  it("compares categories with our own average, because the filing sorts items differently", () => {
    expect(comparingOf(null, "category", votes)).toEqual({ by: "category", with: "own", forced: true });
    expect(comparingOf("own", "company", votes)).toEqual({ by: "company", with: "own", forced: false });
    expect(comparingOf(null, "nonsense", votes)).toEqual({ by: "region", with: "filed", forced: false });
    expect(comparingOf(null, null, { ...votes, hasFiled: false }).with).toBe("own");
  });

  it("turns a click on a group into a filter", () => {
    expect(narrowed({ year: ["2025"] }, "region", "Asia")).toEqual({ year: ["2025"], region: ["Asia"] });
    expect(narrowed({}, "guideline", "board")).toEqual({ guideline: ["board"], against_only: true });
    expect(narrowed({}, "fund", "npx_urth_demo")).toEqual({ source: ["npx_urth_demo"] });
  });
});

let address = "";
function Address() { address = decodeURIComponent(useLocation().search.replaceAll("+", " ")); return null; }
const LINES: Line[] = [
  line({ item_id: "a", company: "Zinc Corp", isin: "US1", source: "vds", meeting_id: "m1", rationale: "Against - Not independent.", guidelines: [{ id: "board", section: "1.1", expects: "Independent directors" }], issue: "elect ann lee", pillar: "G", country: "US" }),
  line({ item_id: "b", company: "alpha AG", isin: "DE1", source: "vds", meeting_id: "m2", meeting_date: null, description: null, issue: "accounts", vote: null, against_management: false, proponent: "shareholder", categories: [], pillar: "G", country: "DE" }),
];
const asked = () => vi.mocked(votingApi.lines).mock.calls.map(([filters, page]) => ({ ...filters, ...page }));
async function open(search: string, { data = DATA, total = 2, lines = LINES }: { data?: Cube; total?: number; lines?: Line[] } = {}) {
  vi.spyOn(votingApi, "cube").mockResolvedValue(data);
  vi.spyOn(votingApi, "lines").mockImplementation(async (filters, page) => ({ total: filters.against_only ? 1 : total, items: page.limit === 1 ? lines.slice(0, 1) : lines }) as never);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[`/${search}`]}><Address /><PanelHost><VotingAnalytics /></PanelHost></MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.queryByText("Loading votes…")).toBeNull());
}
const region = (name: string | RegExp) => screen.getAllByRole("region", { name }).find((r) => r.querySelector("h2"))!;
const titles = () => screen.getAllByRole("region").map((r) => r.querySelector("h2")?.textContent).filter(Boolean);
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

beforeEach(() => {
  localStorage.clear();
  Element.prototype.scrollIntoView = vi.fn();
  window.scrollTo = vi.fn() as never;
  vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines as never);
  vi.spyOn(votingApi, "repeats").mockResolvedValue(repeats);
  vi.spyOn(votingApi, "layouts").mockResolvedValue([] as never);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the page Proposals", () => {
  it("opens from a bar of the overview with that filter, and leads back to all", async () => {
    await open("");
    fireEvent.click(within(region("Where we vote against management")).getByRole("button", { name: /^Director elections/ }));
    expect(address).toBe("?view=proposals&category=DIRECTOR ELECTIONS");
    expect(titles()).toEqual(["46 proposals, 31 voted against management (67.4%)"]);
    press("Remove filter Director elections");
    expect(titles()).toEqual(["47 proposals, 32 voted against management (68.1%)"]);
  });

  it("opens from the parts of a donut, by the list and by the ring", async () => {
    await open("");
    fireEvent.click(within(region("How we voted")).getByRole("button", { name: /^Against/ }));
    expect(address).toBe("?view=proposals&vote=against");
  });

  it("sorts by a column, the other way round on the second click", async () => {
    await open("?view=proposals");
    await screen.findByText("alpha AG");
    const head = (name: string) => screen.getByRole("columnheader", { name });
    expect(head("Date").getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(within(head("Company")).getByRole("button"));
    await waitFor(() => expect(asked().at(-1)).toMatchObject({ sort: "company", desc: false }));
    fireEvent.click(within(head("Company")).getByRole("button"));
    await waitFor(() => expect(asked().at(-1)).toMatchObject({ sort: "company", desc: true }));
    expect(head("Company").getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(within(head("Date")).getByRole("button"));
    await waitFor(() => expect(asked().at(-1)).toMatchObject({ sort: "date", desc: true }));
  });

  it("searches words on the server, for the list and its heading only", async () => {
    await open("?view=proposals&layout=List with charts", { total: 7 });
    const field = screen.getByRole("searchbox", { name: /Search company, item or reason/ });
    expect(screen.getByText("Filters the list only, not the charts and key figures.")).toBeTruthy();
    fireEvent.change(field, { target: { value: "climate" } });
    expect(await screen.findByRole("heading", { name: "7 proposals, 1 voted against management (14.3%)" })).toBeTruthy();
    expect(address).toContain("q=climate");
    expect(within(region("Key figures")).getByText("47")).toBeTruthy();
    fireEvent.change(field, { target: { value: "" } });
    await waitFor(() => expect(address).not.toContain("q="));
  });

  it("takes the filters below the bar and says when nothing fits", async () => {
    await open("?view=proposals", { lines: [], total: 0 });
    fireEvent.change(screen.getByLabelText("Market"), { target: { value: "DE" } });
    expect(address).toBe("?view=proposals&country=DE");
    expect(titles()).toEqual(["20 proposals, 11 voted against management (55.0%)"]);
    fireEvent.click(screen.getByRole("checkbox", { name: "Against management only" }));
    expect(address).toContain("against_only=true");
    expect(screen.queryByRole("button", { name: "Remove filter Against management only" })).toBeNull();
    expect(await screen.findByText("No proposal fits these filters. Remove one of them above.")).toBeTruthy();
  });

  it("lists more on request", async () => {
    await open("?view=proposals", { total: 250 });
    fireEvent.click(await screen.findByRole("button", { name: "List 200 more" }));
    await waitFor(() => expect(asked().at(-1)).toMatchObject({ offset: 200 }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /^List/ })).toBeNull());
  });

  it("opens an item on the right, with the published reason, our expectation and the way to the company", async () => {
    await open("?view=proposals");
    fireEvent.click(await screen.findByRole("button", { name: "Zinc Corp" }));
    const panel = within((await screen.findByText("Published reason")).closest(".va-details") as HTMLElement);
    expect(panel.getByText("Against - Not independent.")).toBeTruthy();
    expect(panel.getByText("Independent directors")).toBeTruthy();
    fireEvent.click(panel.getByRole("button", { name: "Open the meeting" }));
    expect(await screen.findByText("Zinc Corp, 3 May 2025")).toBeTruthy(); // the meeting is still that of the company
    fireEvent.click(within(screen.getByText("Zinc Corp, 3 May 2025").closest(".va-details") as HTMLElement).getByRole("button", { name: "elect ann lee" }));
    press("Open the company page");
    expect(address).toBe("?view=company&company=US1");
  });
});

describe("the page Benchmark", () => {
  it("says what is compared, how to read it and what to do", async () => {
    await open("?view=benchmark");
    expect(screen.getByText("At the 3 meetings where both voted, we voted against management on 44.4% of items, the index fund on 3.7%.")).toBeTruthy();
    expect(titles()).toEqual(["How to read this page", "Share against management by region", "Over the years", "New topics on the agenda"]);
    for (const name of ["What is compared", "How to read it", "What to do with it"]) expect(screen.getByRole("heading", { name }).nextElementSibling!.textContent!.length).toBeGreaterThan(40);
    const rows = within(region(/^Share against/)).getAllByRole("button", { name: /Our votes/ });
    expect(rows.map((r) => r.getAttribute("aria-label"))).toEqual(["North America, Our votes 64.7%, Index fund 5.9%", "Europe (ex-UK), Our votes 10.0%, Index fund 0.0%"]);
    expect(rows[0].textContent).toContain("+58.8");
  });

  it("goes from a region to its companies and from a company to its page", async () => {
    await open("?view=benchmark");
    fireEvent.click(screen.getByRole("button", { name: /^North America, Our votes/ }));
    expect(address).toBe("?view=benchmark&region=North America&by=company");
    fireEvent.click(screen.getByRole("button", { name: /^Zinc Corp, Our votes/ }));
    expect(address).toBe("?view=company&company=US1");
  });

  it("explains why categories have another comparison, and leads to their proposals", async () => {
    await open("?view=benchmark&year=2025");
    fireEvent.change(screen.getByLabelText("Compare by"), { target: { value: "category" } });
    expect((screen.getByLabelText("Compare with") as HTMLSelectElement).value).toBe("own");
    expect(screen.getAllByText(/The filing of the index fund sorts items into other categories than our data/)).toHaveLength(2);
    expect(screen.getByText(/^We vote against management on 75\.7% of items\. .* is furthest from the average/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Shareholder rights, Our votes/ }));
    expect(address).toBe("?view=proposals&year=2025&category=SHAREHOLDER RIGHTS AND DEFENSES");
  });

  it("shows every widget as a table", async () => {
    await open("?view=benchmark&compare=own&by=company");
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "Europe (ex-UK)" } });
    press("Tables");
    const cells = (name: string | RegExp) => [...region(name).querySelectorAll("tbody tr")].map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent));
    expect(cells(/^Share against/)).toEqual([["alpha AG", "20", "55.0%", "68.1%", "−13.1"]]);
    expect(cells("Over the years")).toEqual([["2024", "0", "–", "40.0%"], ["2025", "20", "55.0%", "75.7%"]]);
    expect(cells("New topics on the agenda")).toEqual([["AI governance", "1", "1", "1", "100.0%"]]);
    fireEvent.change(screen.getByLabelText("Sector"), { target: { value: "Energy" } });
    expect(screen.getByText("No meetings in this selection. Widen the region, sector or year.")).toBeTruthy();
    expect(screen.getByText("There is no meeting in this selection.")).toBeTruthy();
  });

  it("needs our own votes", async () => {
    await open("?view=benchmark", { data: filedOnly() });
    expect(screen.getByText("The comparison needs our own votes. None are loaded.")).toBeTruthy();
  });
});
