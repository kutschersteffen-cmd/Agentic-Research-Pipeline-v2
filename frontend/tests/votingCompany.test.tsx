import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { VotingAnalytics } from "../src/features/stewardiq/voting/VotingAnalytics";
import { votingApi, type Line } from "../src/features/stewardiq/voting/api";
import { filedShare, findCompany, firstCompany, linksOf, meetingsOf, peersOf, reasonsOf, searchCompanies, shownItems } from "../src/features/stewardiq/voting/company";
import { select, votesOf, type Cube } from "../src/features/stewardiq/voting/cube";
import { PanelHost } from "./PanelHost";
import { cube, filedOnly, guidelines, line, repeats } from "./votingFixture";

const INDEPENDENCE = { id: "board.independence", section: "1.1.9", expects: "A majority of independent directors" };
const DERIVED = { id: "board", section: null, expects: "Named candidates" };
const vote = (id: string, meeting: string, item: string, more: Partial<Line> = {}): Line => line({
  item_id: id, meeting_id: `m${meeting}`, meeting_date: meeting, meeting_type: "Annual", item_number: id.slice(-1), description: item, issue: item, isin: "DE0000000001", country: "DE", source: "vds",
  pillar: "G", proponent: "issuer", management_recommendation: "for", ...more,
});
const supported = { vote: "for", against_management: false } as const;
const WORDS = "Against - 1.1.9. The nominee is not independent and sits on the audit committee.";
const LINES: Line[] = [
  vote("a1", "2025-05-03", "Elect Ann Lee", { rationale: WORDS, guidelines: [INDEPENDENCE] }),
  vote("a2", "2025-05-03", "Approve the accounts", supported),
  vote("a3", "2025-05-03", "Climate report", { vote: "for", proponent: "shareholder", pillar: "E", guidelines: [] }),
  vote("b1", "2024-05-02", "Elect Ann Lee", { guidelines: [DERIVED] }),
  vote("b2", "2024-05-02", "Elect Bob Ray", { rationale: "Against - 1.1.9. Not independent.", guidelines: [INDEPENDENCE] }),
];

describe("one company in the votes", () => {
  const votes = votesOf(cube());

  it("is found by a name in any spelling and by its ISIN", () => {
    expect(["acme ag", "Acme", " DE0000000001 "].map((asked) => findCompany(votes, asked)?.name)).toEqual(["Acme AG", "Acme AG", "Acme AG"]);
    expect(findCompany(votes, "Acme AG")).toMatchObject({ sector: "Utilities", region: "Europe (ex-UK)", country: "DE", funds: ["World ETF", "DAX ETF"], source: "vds", filters: { company: ["DE0000000001"], source: ["vds"] } });
    expect(findCompany(votes, "Nobody")).toBeNull();
  });

  it("shows our own votes, and the filed ones only where we have none", () => {
    expect(findCompany(votes, "Borealis Inc")?.source).toBe("vds");
    expect(findCompany(votesOf(filedOnly()), "Borealis Inc")).toMatchObject({ source: "npx_urth_demo", funds: [], filters: { company: ["Borealis Inc"], source: ["npx_urth_demo"] } });
  });

  it("starts with the company we voted against most often, and offers what begins with the text first", () => {
    expect(firstCompany(votes)?.name).toBe("Acme AG");
    expect(firstCompany(votesOf(cube({ meetings: [], companies: [] })))).toBeNull();
    const names = ["Arca Acme", "Megacme", "Acme AG", "Zeta"].map((name) => ({ isin: null, name, names: [name], sector: "Energy" }));
    const many = votesOf(cube({ companies: names, meetings: names.map((_, i) => ["vds", "2025-01-01", i, "US", "North America", "Annual", [0], [0, 1]]) as Cube["meetings"] }));
    expect(searchCompanies(many, "acme").map((h) => h.name)).toEqual(["Acme AG", "Arca Acme", "Megacme"]);
    expect(searchCompanies(votes, "de00").map((h) => h.isin)).toEqual(["DE0000000001"]);
  });

  it("compares with peers of the same sector and region that have at least 30 items", () => {
    const names = Array.from({ length: 14 }, (_, i) => ({ isin: null, name: `C${i}`, names: [`C${i}`], sector: "Energy" }));
    const data = votesOf(cube({ companies: names, meetings: names.map((_, i) => ["vds", "2025-01-01", i, "US", "North America", "Annual", [0], [0, 40 + i, 1, i === 13 ? 1 : i]]).concat([["vds", "2025-01-02", 0, "US", "North America", "Annual", [0], [0, 1]]]) as Cube["meetings"] }));
    const self = findCompany(data, "C13")!;
    const ends = peersOf(data, self, "ends");
    expect([ends.of, ends.peers.map((p) => p.key)]).toEqual([13, ["C12", "C11", "C10", "C9", "C8", "C4", "C3", "C2", "C1", "C13", "C0"]]);
    expect(peersOf(data, self, "largest").peers).toHaveLength(9);
    expect(peersOf(votes, { ...self, sector: null }, "ends")).toEqual({ peers: [], of: 0 });
  });

  it("takes the filed votes at the same meetings only", () => {
    const borealis = findCompany(votes, "Borealis Inc")!;
    expect(filedShare(votes, borealis, select(votes, borealis.filters))).toBeCloseTo(100 / 3);
    expect(filedShare(votes, borealis, select(votes, { ...borealis.filters, year: ["2024"] }))).toBeNull();
  });
});

describe("votes against from meeting to meeting", () => {
  const meetings = meetingsOf(LINES);

  it("stand in one column per meeting, the oldest first, and link the same item", () => {
    expect(meetings.map((m) => [m.date, m.against, m.lines.length])).toEqual([["2024-05-02", 2, 2], ["2025-05-03", 2, 3]]);
    expect(linksOf(meetings.map((m) => m.lines.map((l) => ({ line: l })))).map(({ from, to }) => [from.line.item_id, to.line.item_id])).toEqual([["b1", "a1"]]);
  });

  it("can be narrowed to repeated items or repeated reasons", () => {
    const ids = (choice: Parameters<typeof shownItems>[1]) => meetings.flatMap((m) => shownItems(meetings, choice)(m).map((l) => l.item_id));
    expect([ids("against"), ids("repeated"), ids("reason"), ids("all")]).toEqual([["b1", "b2", "a1", "a3"], ["b1", "a1"], ["b2", "a1"], ["b1", "b2", "a1", "a2", "a3"]]);
  });

  it("are grouped by guideline, the ones that come back first", () => {
    expect(reasonsOf(meetings).map((r) => [r.id, r.derived, r.at.size])).toEqual([["board.independence", false, 2], ["board", true, 1]]);
  });
});

let address = "";
function Address() { address = useLocation().search; return null; }
async function open(search: string, data: Cube = cube(), lines = LINES) {
  vi.spyOn(votingApi, "cube").mockResolvedValue(data);
  vi.spyOn(votingApi, "lines").mockImplementation(async (filters) => { const items = filters.company?.[0] === "DE0000000001" ? lines : []; return { total: items.length, items } as never; });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[`/${search}`]}><Address /><PanelHost><VotingAnalytics /></PanelHost></MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.queryByText("Loading votes…")).toBeNull());
}
const LINKED = "Votes against, linked across meetings";
const LINKED_LAYOUT = `?view=company&company=Acme AG&layout=${LINKED}`;
const region = (name: string) => screen.getAllByRole("region", { name }).find((r) => r.querySelector("h2"))!;
const press = (within_: HTMLElement, name: string | RegExp) => fireEvent.click(within(within_).getByRole("button", { name }));
const titles = () => screen.getAllByRole("region").map((r) => r.querySelector("h2")?.textContent).filter(Boolean);
const search = () => screen.getByRole("combobox", { name: "Search company or ISIN" }) as HTMLInputElement;
const texts = (selector: string) => [...region(LINKED).querySelectorAll(selector)].map((t) => t.textContent);

describe("the Company page", () => {
  beforeEach(() => {
    localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(votingApi, "guidelines").mockResolvedValue([...guidelines, { id: "board", name: "Board composition", expects: "Named candidates" }] as never);
    vi.spyOn(votingApi, "repeats").mockResolvedValue(repeats);
    vi.spyOn(votingApi, "layouts").mockResolvedValue([] as never);
    vi.spyOn(api, "getCompany").mockRejectedValue(new Error("404: Company not found"));
  });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  it("names the company and compares its votes with our average", async () => {
    await open("?view=company&company=Acme AG");
    expect(screen.getByRole("heading", { name: "Acme AG" })).toBeTruthy();
    expect(screen.getByText("Utilities · Germany · DE0000000001 · held by World ETF, DAX ETF")).toBeTruthy();
    expect(screen.getByText("We voted against management on 5 of 9 items (55.6%). Our average across all companies is 41.7%, and 55.6% for Utilities in Europe (ex-UK).")).toBeTruthy();
    expect(titles()).toEqual(["Key figures", "Against management by year", "What we voted against", "How we voted by year", "E, S and G", LINKED, "Comparison with peers", "Master data", "Funds that hold the share", "Agenda and votes"]);
    expect(within(region("Key figures")).getByText("+13.9 points to our average")).toBeTruthy();
    expect(within(region("Comparison with peers")).getByText("No other company of this sector and region has at least 30 items.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Filters" })).toBeNull();
  });

  it("finds another company in the search, which stays where it is", async () => {
    await open("?view=company&company=Acme AG&year=2025");
    expect(search().value).toBe("Acme AG");
    const place = search().parentElement!.previousElementSibling;
    fireEvent.change(search(), { target: { value: "bor" } });
    fireEvent.click(screen.getByRole("option", { name: /Borealis Inc/ }));
    expect(screen.getByRole("heading", { name: "Borealis Inc" })).toBeTruthy();
    expect([search().value, search().parentElement!.previousElementSibling, screen.queryByRole("button", { name: /Change company/ })]).toEqual(["Borealis Inc", place, null]);
    await waitFor(() => expect(new URLSearchParams(address).get("company")).toBe("Borealis Inc"));
    expect(new URLSearchParams(address).get("year")).toBe("2025");
  });

  it("answers the arrow keys, Enter and Escape in the search", async () => {
    await open("?view=company");
    fireEvent.change(search(), { target: { value: "c" } });
    expect(within(screen.getByRole("listbox")).getAllByRole("option").map((o) => o.getAttribute("aria-selected"))).toEqual(["true", "false"]);
    fireEvent.keyDown(search(), { key: "ArrowDown" });
    fireEvent.keyDown(search(), { key: "ArrowUp" });
    fireEvent.keyDown(search(), { key: "ArrowDown" });
    fireEvent.keyDown(search(), { key: "Enter" });
    expect(search().value).toBe("Borealis Inc");
    fireEvent.change(search(), { target: { value: "xyz" } });
    expect(screen.getByText("No company with this name or ISIN.")).toBeTruthy();
    fireEvent.keyDown(search(), { key: "Escape" });
    expect(search().value).toBe("Borealis Inc");
    fireEvent.change(search(), { target: { value: "acme" } });
    fireEvent.blur(search());
    expect(search().value).toBe("Borealis Inc");
  });

  it("says when a link names a company without votes", async () => {
    await open("?view=company&company=Nobody");
    expect(screen.getByText("No votes on “Nobody” are stored. Search for another name or an ISIN.")).toBeTruthy();
    fireEvent.change(search(), { target: { value: "Acme" } });
    fireEvent.click(screen.getByRole("option", { name: /Acme AG/ }));
    expect(screen.getByRole("heading", { name: "Acme AG" })).toBeTruthy();
  });

  it("starts the linked layout with a column per meeting; published reasons stand upright, derived ones in italics", async () => {
    await open(LINKED_LAYOUT);
    expect(titles()[0]).toBe(LINKED);
    expect(texts(".va-date")).toEqual(["2 May 2024", "3 May 2025"]);
    expect(texts(".va-why[data-derived]")).toEqual(["Board composition"]);
    expect(texts(".va-why:not([data-derived])").join(" ")).toContain("Against - 1.1.9. Not independent.");
    expect(texts(".va-why:not([data-derived])").join(" ")).toContain(WORDS);
    expect(texts(".va-link-line")).toHaveLength(1);
  });

  it("shows the lines without reasons, cards and a table", async () => {
    await open(LINKED_LAYOUT);
    const widget = region(LINKED);
    press(widget, "Lines only");
    expect([texts(".va-why").length, texts(".va-link-line").length]).toEqual([0, 1]);
    press(widget, "Repeated only");
    expect(texts(".va-item")).toHaveLength(2);
    press(widget, "Cards");
    expect(within(widget).getAllByText("Against management, Director elections, against 2 times")).toHaveLength(2);
    press(widget, "Table");
    expect(within(widget).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Item", "2024", "2025", "Guideline", "Published reason", "Our guideline expects"]);
    expect(within(widget).getByText(WORDS)).toBeTruthy();
    press(widget, "Lines only");
    expect(texts(".va-item")).toHaveLength(2);
  });

  it("links two different items that were voted against for the same reason with one line", async () => {
    await open(LINKED_LAYOUT);
    const widget = region(LINKED);
    press(widget, "Same reason");
    expect(texts(".va-link-line")).toHaveLength(1);
    press(widget, /^Board composition, 1 item$/);
    const panel = screen.getByRole("heading", { name: "Items on 2 May 2024" }).closest(".va-details") as HTMLElement;
    press(panel, "Elect Ann Lee");
    expect(screen.getByText("None. The guideline below follows from the type of item.")).toBeTruthy();
    press(widget, "Lines only");
    expect(texts("text")).toContain("Independence");
    expect(widget.textContent).not.toContain("A majority of independent directors");
  });

  it("opens the details of an item, of its meeting and of another item from there", async () => {
    await open(LINKED_LAYOUT);
    const widget = region(LINKED);
    fireEvent.keyDown(within(widget).getByRole("button", { name: /^1 Elect Ann Lee.*not independent/ }), { key: "Enter" });
    const details = () => document.querySelector(".va-details") as HTMLElement;
    expect(within(details()).getByRole("heading", { name: "Published reason" }).nextElementSibling?.textContent).toBe(WORDS);
    expect(within(details()).getByRole("heading", { name: "Our guideline expects" }).nextElementSibling?.textContent).toBe("IndependenceSection 1.1.9A majority of independent directors");
    expect(within(within(details()).getByRole("region", { name: "The same item at other meetings" })).getByText("2 May 2024")).toBeTruthy();
    expect(within(within(details()).getByRole("region", { name: "Voted against for the same reason" })).getByText("Elect Bob Ray")).toBeTruthy();
    expect(within(details()).getByText("World ETF")).toBeTruthy();
    press(details(), "Open the meeting");
    expect(within(details()).getByText("We voted against management on 2 of 3 items.")).toBeTruthy();
    press(details(), "Climate report");
    expect(within(details()).getByText("For, against management")).toBeTruthy();
    press(details(), "Open the meeting");
    press(details(), "Approve the accounts");
    expect(within(details()).queryByRole("heading", { name: "Published reason" })).toBeNull();
  });

  it("highlights an item at every meeting, and opens a meeting from its date", async () => {
    await open(LINKED_LAYOUT);
    const widget = region(LINKED);
    const [first] = within(widget).getAllByRole("button", { name: /Elect Ann Lee/ });
    fireEvent.pointerEnter(first);
    expect(widget.querySelectorAll("[data-on]")).toHaveLength(3); // both items and their line
    fireEvent.pointerLeave(first);
    expect(widget.querySelectorAll("[data-on]")).toHaveLength(0);
    press(widget, /^Meeting of 2 May 2024/);
    expect(screen.getByText("Acme AG, 2 May 2024")).toBeTruthy();
  });

  it("shows the agenda of one meeting, of the chosen year", async () => {
    await open("?view=company&company=Acme AG");
    const agenda = region("Agenda and votes");
    const rows = () => within(agenda).getAllByRole("row").slice(1).map((r) => r.children[1].textContent);
    expect(rows()).toEqual(["Elect Ann Lee", "Approve the accounts", "Climate report"]);
    press(agenda, "Against management");
    expect(rows()).toEqual(["Elect Ann Lee", "Climate report"]);
    fireEvent.change(within(agenda).getByRole("combobox", { name: "Meeting" }), { target: { value: "m2024-05-02" } });
    expect(rows()).toEqual(["Elect Ann Lee", "Elect Bob Ray"]);
    press(agenda, "Meeting details");
    expect(screen.getByText("Acme AG, 2 May 2024")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2025" }));
    await waitFor(() => expect(rows()).toEqual(["Elect Ann Lee", "Climate report"]));
  });

  it("puts every widget into a table at once", async () => {
    await open("?view=company&company=Acme AG");
    fireEvent.click(screen.getByRole("button", { name: "Tables" }));
    const cells = (name: string) => within(region(name)).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(cells("Against management by year")).toEqual([["2024", "5", "2", "40.0%", "40.0%", "40.0%"], ["2025", "4", "3", "75.0%", "75.0%", "42.9%"]]);
    expect(cells("What we voted against")[0]).toEqual(["Director elections", "2", "4", "6"]);
    expect(cells("How we voted by year")).toEqual([["2024", "2", "2", "1", "5"], ["2025", "1", "3", "0", "4"]]);
    expect(cells("E, S and G")).toEqual([["Environment", "0", "0", "0"], ["Social", "0", "0", "0"], ["Governance", "4", "5", "9"]]);
    expect(cells("Funds that hold the share").map((r) => [r[0], r[3]])).toEqual([["World ETF", "2"], ["DAX ETF", "1"]]);
  });

  it("takes the master data from the register, and says what is missing", async () => {
    vi.mocked(api.getCompany).mockResolvedValue({ isic_code: "3510", fiscal_year_end: "12-31", sector: null, identifiers: [{ scheme: "LEI", value: "LEI1", valid_from: "2025-01-01", valid_to: null }] } as never);
    await open("?view=company&company=Acme AG");
    await waitFor(() => expect(within(region("Master data")).getByText("LEI1")).toBeTruthy());
    expect(api.getCompany).toHaveBeenCalledWith("ISIN:DE0000000001");
    expect(within(region("Master data")).getAllByText("Not in the data")).toHaveLength(2); // ticker and CIK
  });

  it("does not pass off an error of the register as missing data", async () => {
    vi.mocked(api.getCompany).mockRejectedValue(new Error("500: broken"));
    await open("?view=company&company=Acme AG");
    await waitFor(() => expect(within(region("Master data")).getByRole("alert").textContent).toBe("The company register could not be read."));
  });

  it("shows the filed votes without guidelines when we hold none of our own", async () => {
    const filed = [vote("n1", "2025-06-10", "Elect Cy Dow", { isin: null, company: "Borealis Inc", source: "npx_urth_demo", rationale: null, guidelines: [] })];
    await open("?view=company&company=Borealis", filedOnly());
    expect(screen.getByText(/No votes on “Borealis” are stored/)).toBeTruthy();
    cleanup();
    vi.spyOn(votingApi, "lines").mockResolvedValue({ total: 1, items: filed } as never);
    vi.spyOn(votingApi, "cube").mockResolvedValue(filedOnly());
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/?view=company"]}><PanelHost><VotingAnalytics /></PanelHost></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("The index fund voted against management on 1 of 3 items (33.3%). Its average across all companies is 33.3%, and 33.3% for Energy in North America.")).toBeTruthy();
    const widget = region(LINKED);
    await waitFor(() => expect(widget.querySelectorAll(".va-item")).toHaveLength(1));
    expect(widget.querySelectorAll(".va-why")).toHaveLength(0);
    press(widget, "Same reason");
    expect(within(widget).getByText("The filing names no reason for these votes.")).toBeTruthy();
    expect(within(region("Funds that hold the share")).getByText("The filing names no single fund.")).toBeTruthy();
  });

  it("says that no votes are loaded", async () => {
    await open("?view=company", cube({ meetings: [], companies: [], kinds: [] }));
    expect(screen.getByText("No voting data is loaded.")).toBeTruthy();
  });

  it("adds a chart that makes sense for one company", async () => {
    await open("?view=company&company=Acme AG");
    fireEvent.click(screen.getAllByRole("button", { name: "+ Add widget" })[0]);
    const what = screen.getByLabelText("What to show") as HTMLSelectElement;
    expect(what.value).toBe("category");
    const offered = [...what.options].map((o) => o.value);
    expect(offered).toEqual(expect.arrayContaining(["timeline", "peers", "agenda", "year"]));
    expect(offered).not.toEqual(expect.arrayContaining(["sector"]));
    fireEvent.change(what, { target: { value: "timeline" } });
    await waitFor(() => expect(titles().filter((t) => t === LINKED)).toHaveLength(2));
  });
});
