import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import * as client from "../src/api/client";
import { elementPng, lightTokens } from "../src/components/charts/elementPng";
import { createQueryClient } from "../src/lib/queryClient";
import { votingApi, type Line } from "../src/features/stewardiq/voting/api";
import { scopeText, sheetOf, tableIn, type Sheet } from "../src/features/stewardiq/voting/files";
import { VotingAnalytics } from "../src/features/stewardiq/voting/VotingAnalytics";
import { PanelHost } from "./PanelHost";
import { cube, guidelines, line, repeats } from "./votingFixture";

const INDEPENDENCE = { id: "board.independence", section: "1.1.9", expects: "A majority of independent directors" };
const vote = (id: string, date: string, item: string, more: Partial<Line> = {}) => line({ item_id: id, meeting_id: `m${date}`, meeting_date: date, item_number: id.slice(-1), description: item, issue: item, isin: "DE0000000001", source: "vds", ...more });
const LINES = [
  vote("a1", "2025-05-03", "Elect Ann Lee", { rationale: "Against - 1.1.9. Not independent.", guidelines: [INDEPENDENCE] }),
  vote("a2", "2025-05-03", "Approve the accounts", { vote: "for", against_management: false }),
  vote("b1", "2024-05-02", "Elect Ann Lee", { guidelines: [{ ...INDEPENDENCE, section: null }] }),
];
type Body = { title: string; scope_text: string; layout: string; color: string; widgets: Sheet[] };
const saved = () => vi.mocked(client.downloadFile).mock.calls.map(([url, , body]) => ({ url, body: body as Body }));

beforeEach(() => {
  localStorage.clear();
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(votingApi, "cube").mockResolvedValue(cube());
  vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines as never);
  vi.spyOn(votingApi, "repeats").mockResolvedValue(repeats);
  vi.spyOn(votingApi, "layouts").mockResolvedValue([]);
  vi.spyOn(votingApi, "fundGroups").mockResolvedValue([]);
  vi.spyOn(votingApi, "lines").mockResolvedValue({ total: LINES.length, items: LINES } as never);
  vi.spyOn(client.api, "getCompany").mockRejectedValue(new Error("404: no such company"));
  vi.spyOn(client, "downloadFile").mockResolvedValue();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); document.head.innerHTML = ""; });

async function open(search: string) {
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/${search}`]}><PanelHost><VotingAnalytics /></PanelHost></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(screen.queryByText(/^Loading/)).toBeNull());
}
const choose = (menu: string, item: string) => { fireEvent.click(screen.getByRole("button", { name: menu })); fireEvent.click(within(screen.getByRole("menu", { name: menu })).getByRole("menuitem", { name: item })); };
const place = (html: string) => Object.assign(document.createElement("div"), { innerHTML: html });

describe("the file of a page or a widget", () => {
  it("holds a sheet per widget of a company; the timeline lists every vote against (AC-85)", async () => {
    await open("?view=company&company=Acme AG&year=2025");
    choose("Export report", "Excel");
    await screen.findByText("The file is saved.");
    const [{ url, body }] = saved();
    expect(url).toMatch(/\/votes\/dashboards\/export\/xlsx$/);
    expect(body).toMatchObject({ title: "Acme AG, voting report", scope_text: "Company profile. 2025", layout: "report", color: "#2A6FBB" });
    expect(body.widgets.map((w) => w.title)).toEqual(["Key figures", "Against management by year", "What we voted against", "How we voted by year", "E, S and G", "Votes against, linked across meetings", "Comparison with peers", "Master data", "Funds that hold the share", "Agenda and votes"]);
    const sheet = (title: string) => body.widgets.find((w) => w.title.startsWith(title))!;
    expect(sheet("Votes against")).toMatchObject({
      columns: ["Date", "Item no.", "Item", "Our vote", "Guideline", "Published reason", "Our guideline expects"],
      rows: [
        ["3 May 2025", "1", "Elect Ann Lee", "Against", "Independence", "Against - 1.1.9. Not independent.", "A majority of independent directors"],
        ["2 May 2024", "1", "Elect Ann Lee", "Against", "Independence (derived)", null, "A majority of independent directors"],
      ],
    });
    expect(sheet("Votes against").subtitle).toBe("Every item we voted against, with its reason. Acme AG. All years. A reason marked (derived) follows from the type of item, all others are published.");
    expect(sheet("Key figures").rows.slice(0, 2)).toEqual([["Meetings", 1, null], ["Items voted", 4, null]]);
    expect(sheet("Agenda").rows.map((r) => r[0])).toEqual(["3 May 2025", "3 May 2025"]); // every meeting of the chosen year
    expect(sheet("Funds").rows).toEqual([["World ETF", "Voted", "Voted", 2], ["DAX ETF", "Voted", null, 1]]);
    expect(JSON.stringify(body)).not.toMatch(/vds|npx_urth_demo|mtg_|vitem_/); // AC-88
    expect(document.querySelector(".va-file")).toBeNull();
  });

  it("holds one widget alone, with the title it shows", async () => {
    await open("?view=proposals&category=AUDIT-RELATED");
    choose("Export Proposals", "PowerPoint");
    await screen.findByText("The file is saved.");
    const [{ url, body }] = saved();
    expect(url).toMatch(/pptx$/);
    expect(body.widgets).toHaveLength(1);
    expect(body.widgets[0].title).toMatch(/^\d+ proposals?, \d+ voted against management/);
    expect(body.widgets[0].subtitle).toBe("All years; proposal category Audit.");
  });

  it("says why no file came, and offers the export again", async () => {
    vi.mocked(client.downloadFile).mockRejectedValue(new Error("413: The export is too large; leave out widgets or rows."));
    await open("?view=benchmark");
    choose("Export", "Word");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByRole("menuitem", { name: "PDF" }).getAttribute("aria-disabled")).toBe("true"); // one file at a time
    expect(await screen.findByText("The export is too large; leave out widgets or rows.")).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "PDF" }).getAttribute("aria-disabled")).not.toBe("true");
  });

  it("gives every vote line of the chosen year as CSV (AC-118)", async () => {
    await open("?year=2025");
    choose("Export", "Vote lines (CSV)");
    await screen.findByText("The file is saved.");
    expect(saved()[0].url).toMatch(/\/votes\/export\?format=csv&year=2025$/);
  });
});

describe("reading a widget", () => {
  it("takes numbers as numbers, names dots and leaves out what only the screen needs", () => {
    const { columns, rows, notes } = tableIn(place(`<p class="wg-note">Ten rows.<span data-screen> Click one.</span></p><table><thead><tr><th>Item<span aria-hidden="true">↑</span></th><th>Items</th><th>Vote</th></tr></thead>
      <tbody><tr><td>A</td><td data-number>1,204</td><td><i role="img" aria-label="Against management"></i>For</td></tr><tr><td>2024</td><td data-number>–</td><td><i role="img" aria-label="Against management"></i>Against</td></tr></tbody></table>`));
    expect(columns).toEqual(["Item", "Items", "Vote"]);
    expect(rows).toEqual([["A", 1204, "For (against management)"], ["2024", null, "Against"]]);
    expect(notes).toEqual(["Ten rows."]);
  });

  it("takes the message of a widget without figures", () => {
    expect(tableIn(place(`<p class="wg-note">No votes in this selection.</p>`))).toEqual({ columns: ["Result"], rows: [["No votes in this selection."]], notes: [] });
  });

  it("cuts to what the format takes and says so", () => {
    const table = { columns: ["A"], rows: Array.from({ length: 1200 }, (_, i) => [i]), notes: [] };
    expect(sheetOf("T", ["About"], table, null, "xlsx").rows).toHaveLength(1200);
    const sheet = sheetOf("T", ["About", ""], table, null, "pdf");
    expect([sheet.rows.length, sheet.subtitle]).toEqual([1000, "About. The first 1,000 of 1,200 rows."]);
    expect(["pdf", "docx", "xlsx"].map((format) => sheetOf("T", [], table, null, format as "pdf", false).rows.length)).toEqual([100, 100, 1200]); // one of several widgets
    const first = tableIn(place(`<table data-total="5340"><thead><tr><th>A</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table><p class="wg-note" data-screen>The first of 5,340.</p>`));
    expect(["docx", "pptx"].map((format) => sheetOf("T", [], first, null, format as "docx"))).toMatchObject([{ subtitle: "The first 1 of 5,340 rows.", total_rows: 5340 }, { subtitle: "", total_rows: 5340 }]);
  });

  it("puts the selection into words", () => {
    const names = (_: string, key: string) => (key === "npx" ? "Index fund" : key);
    expect(scopeText({ year: ["2025"], sector: ["Energy", "Utilities"], against_only: true, q: "climate", source: ["npx"] }, names)).toBe("2025; sector Energy, Utilities; Index fund; against management only; with the words “climate”");
    expect(scopeText({ source: ["all"] }, names)).toBe("All years; all sources");
  });
});

describe("elementPng", () => {
  const drawn = (width: number, height: number) => {
    const element = document.createElement("div");
    Object.defineProperties(element, { scrollWidth: { value: width }, scrollHeight: { value: height } });
    return element;
  };
  /** jsdom draws nothing: an Image that loads or fails, and a canvas that records what it was told. */
  function stubBrowser(fails = false) {
    let svg = "";
    vi.stubGlobal("Image", class {
      onload = () => {}; onerror = () => {};
      set src(src: string) { svg = decodeURIComponent(src); queueMicrotask(() => (fails ? this.onerror() : this.onload())); }
    });
    const ctx = { fillStyle: "", fillRect: vi.fn(), drawImage: vi.fn() };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx as never);
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,QUJD");
    return { ctx, svg: () => svg };
  }
  const style = (css: string) => document.head.append(Object.assign(document.createElement("style"), { textContent: css }));

  it("draws on white at twice the size, with only the rules it needs", async () => {
    style(".wg-axis { stroke: red; } .other { color: blue; }");
    const { ctx, svg } = stubBrowser();
    expect(await elementPng(drawn(640, 300), /\.wg-/)).toBe("QUJD");
    expect([ctx.fillStyle, ...ctx.drawImage.mock.calls[0].slice(1)]).toEqual(["#fff", 0, 0, 1280, 600]);
    expect(svg()).toContain(".wg-axis");
    expect(svg()).not.toContain(".other");
  });

  it("stays within the size the export takes", async () => {
    const { ctx } = stubBrowser();
    await elementPng(drawn(2000, 9000), /x/);
    const [, , , width, height] = ctx.drawImage.mock.calls[0] as number[];
    expect(Math.max(width, height)).toBeLessThanOrEqual(6000);
    expect(width * height).toBeLessThanOrEqual(16_000_000);
  });

  it("gives null for nothing drawn and when the browser cannot draw", async () => {
    stubBrowser(true);
    expect(await elementPng(drawn(0, 0), /x/)).toBeNull();
    expect(await elementPng(drawn(10, 10), /x/)).toBeNull();
  });

  it("reads the light values of the tokens, whatever theme is on", () => {
    style(`:root { --arp-ink: #fff; --gap: 4px; } :root[data-theme="light"] { --arp-ink: #071426; }`);
    expect(lightTokens()).toEqual({ "--arp-ink": "#071426", "--gap": "4px" });
  });
});
