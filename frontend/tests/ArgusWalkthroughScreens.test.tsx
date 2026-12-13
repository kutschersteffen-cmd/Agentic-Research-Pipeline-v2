// walkthrough-pages slice 3: the whole-run filters, status dots, picked-value panel, and page lines in the one-value view.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { api } from "../src/api/client";
import { Evidence } from "../src/components/WalkthroughEvidence";
import { ArgusWalkthrough } from "../src/pages/ArgusWalkthrough";
import type { RunWalkthrough, Walkthrough, WalkthroughPassage } from "../src/types";

vi.mock("../src/api/client", async (orig) => ({
  ...(await orig<typeof import("../src/api/client")>()),
  fetchFile: vi.fn(async () => ({ blob: new Blob(["x"], { type: "image/png" }), filename: null })),
}));

type Cell = RunWalkthrough["cells"][number];
const cell = (o: Partial<Cell> = {}): Cell => ({
  field: "Capex", field_id: "capex", company_id: "c1", company: "Acme", period_end: "2025-12-31", seconds: 48,
  steps: { find: 5, extract: 20, check: 10, combine: 3 }, status: "accepted", cost_usd: 0.0035, grouped: false, ...o,
});
const run = (cells: Cell[], o: Partial<RunWalkthrough> = {}): RunWalkthrough => ({
  run_id: "r1", values: 60, seconds: 462, tokens: 1000, cost_usd: 1, disagreed: 0, cells, reads: { c1: 14 }, matching: cells.length, truncated: false,
  companies: [{ company_id: "c1", company: "Acme" }, { company_id: "c2", company: "Beta" }],
  fields: [{ field_id: "capex", field: "Capex" }, { field_id: "revenue", field: "Revenue" }], ...o,
});
const pass = (rank: number, o: Partial<WalkthroughPassage> = {}): WalkthroughPassage => ({
  rank, doc_id: "d1", doc_title: "Annual report", section: "Capex", char_start: 10 * rank, char_end: 10 * rank + 5, text: `Capex was ${rank}.`,
  scores: { bm25: 3.2 }, page_start: 2, page_end: 2, pdf: { company_id: "c1", doc_type: "annual_report", filename: "r.pdf", pages: 3 }, ...o,
});

beforeEach(() => {
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
  vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] });
  window.location.hash = "#/home";
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("whole run: filters", () => {
  it("AC-35, AC-35b: a select reloads the cells with its query parameter and rewrites the hash without a history entry", async () => {
    const get = vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell(), cell({ company_id: "c2", company: "Beta" })]));
    window.location.hash = "#/argus/walkthrough/r1";
    const before = window.history.length;
    render(<ArgusWalkthrough params={["r1"]} />);
    fireEvent.change(await screen.findByLabelText("Status"), { target: { value: "needs_you" } });
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "c1" } });
    await waitFor(() => expect(get).toHaveBeenLastCalledWith("r1", { company: "c1", field: "", status: "needs_you", min_cost: "" }));
    expect(window.location.hash).toBe("#/argus/walkthrough/r1?company=c1&status=needs_you");
    expect(window.history.length).toBe(before);
    // the options come from the answer, so a filter does not shrink them
    expect(within(screen.getByLabelText("Company")).getAllByRole("option").map((o) => o.textContent)).toEqual(["All companies", "Acme", "Beta"]);
    expect(within(screen.getByLabelText("Status")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Any status", "Needs you", "Accepted", "Rejected", "Not found"]);
  });

  it("AC-35: the filters in the hash query are applied on load", async () => {
    const get = vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell()]));
    render(<ArgusWalkthrough params={["r1"]} search="?status=needs_you&company=c1&min_cost=0.5" />);
    await screen.findByLabelText("Status");
    expect(get).toHaveBeenCalledWith("r1", { company: "c1", field: "", status: "needs_you", min_cost: "0.5" });
    expect((screen.getByLabelText("Status") as HTMLSelectElement).value).toBe("needs_you");
    expect((screen.getByLabelText("Company") as HTMLSelectElement).value).toBe("c1");
    expect((screen.getByLabelText("Cost at least") as HTMLInputElement).value).toBe("0.5");
  });

  it("Cost at least asks 300 ms after the last keystroke, or at once on Enter, and never undoes a select changed meanwhile", async () => {
    const get = vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell()]));
    window.location.hash = "#/argus/walkthrough/r1";
    render(<ArgusWalkthrough params={["r1"]} />);
    const input = (await screen.findByLabelText("Cost at least")) as HTMLInputElement;
    vi.useFakeTimers();
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "rejected" } });
    fireEvent.change(input, { target: { value: "0.01" } });
    await act(async () => { vi.advanceTimersByTime(299); });
    expect(get).not.toHaveBeenCalledWith("r1", expect.objectContaining({ min_cost: "0.01" }));
    await act(async () => { vi.advanceTimersByTime(2); });
    expect(get).toHaveBeenLastCalledWith("r1", { company: "", field: "", status: "rejected", min_cost: "0.01" });
    fireEvent.change(input, { target: { value: "0.5" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(get).toHaveBeenLastCalledWith("r1", { company: "", field: "", status: "rejected", min_cost: "0.5" });
    expect(window.location.hash).toBe("#/argus/walkthrough/r1?status=rejected&min_cost=0.5");
  });

  it("an answer for older filters than the current ones is ignored", async () => {
    let first: (r: RunWalkthrough) => void = () => {};
    const get = vi.spyOn(api, "getRunWalkthrough")
      .mockResolvedValueOnce(run([cell()]))
      .mockImplementationOnce(() => new Promise((res) => { first = res; }))
      .mockResolvedValue(run([cell({ field: "Revenue", field_id: "revenue" })]));
    window.location.hash = "#/argus/walkthrough/r1";
    render(<ArgusWalkthrough params={["r1"]} />);
    await screen.findByLabelText("Status");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "accepted" } });
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "rejected" } });
    await screen.findByRole("rowheader", { name: "Revenue" });
    await act(async () => first(run([cell({ field: "Late" })])));
    expect(screen.queryByRole("rowheader", { name: "Late" })).toBeNull();
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("AC-36, AC-37: the line under the bar counts the shown values, or names the cap", async () => {
    const get = vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell(), cell({ field: "Revenue", field_id: "revenue" })], { values: 2 }));
    const { unmount } = render(<ArgusWalkthrough params={["r1"]} />);
    expect(await screen.findByText("Showing 2 of 2 values")).toBeTruthy();
    unmount();
    get.mockResolvedValue(run([cell()], { truncated: true, matching: 2400 }));
    render(<ArgusWalkthrough params={["r1"]} />);
    expect(await screen.findByText("Showing the first 2,000 of 2,400 matching values. Narrow the filters.")).toBeTruthy();
  });

  it("a failed reload is shown above the table", async () => {
    const get = vi.spyOn(api, "getRunWalkthrough").mockResolvedValueOnce(run([cell()])).mockRejectedValue(new Error("min_cost must be at least 0"));
    window.location.hash = "#/argus/walkthrough/r1";
    render(<ArgusWalkthrough params={["r1"]} />);
    fireEvent.change(await screen.findByLabelText("Status"), { target: { value: "rejected" } });
    expect((await screen.findByRole("alert")).textContent).toContain("min_cost");
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("with no matching cell the table gives way to a line", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([]));
    render(<ArgusWalkthrough params={["r1"]} />);
    expect(await screen.findByText("No value matches these filters.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByLabelText("Status")).toBeTruthy();
  });
});

describe("whole run: status dots and the picked value", () => {
  it("AC-39: each cell has a dot and its status in hidden text; several periods show the first status present", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([
      cell({ company_id: "c1", status: "accepted" }), cell({ company_id: "c1", period_end: "2024-12-31", status: "not_found" }),
      cell({ company_id: "c2", company: "Beta", status: "needs_you" }),
      cell({ field: "Revenue", field_id: "revenue", status: "rejected" }),
    ]));
    render(<ArgusWalkthrough params={["r1"]} />);
    const table = await screen.findByRole("table", { name: "Seconds per value" });
    const dots = [...table.querySelectorAll(".run-dot")].map((d) => d.getAttribute("data-status"));
    expect(dots).toEqual(["not_found", "needs_you", "rejected"]);
    expect([...table.querySelectorAll("td .visually-hidden")].map((x) => x.textContent?.trim())).toEqual(["Not found", "Needs you", "Rejected"]);
  });

  it("AC-38c: the panel's Cost reads $0.0035, —, then $0.0100 shared call", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([
      cell({ field: "A", field_id: "a", cost_usd: 0.0035, seconds: 1 }), cell({ field: "B", field_id: "b", cost_usd: null, seconds: 2 }),
      cell({ field: "C", field_id: "c", cost_usd: 0.01, grouped: true, seconds: 3 }),
    ]));
    vi.spyOn(api, "getWalkthrough").mockResolvedValue({ passages: [] } as unknown as Walkthrough);
    render(<ArgusWalkthrough params={["r1"]} />);
    const cost = async (name: string) => {
      fireEvent.click(await screen.findByRole("button", { name }));
      return within(screen.getByRole("region", { name: "Steps of this value" })).getByText("Cost").nextElementSibling?.textContent;
    };
    expect(await cost("1 s")).toBe("$0.0035");
    expect(await cost("2 s")).toBe("—");
    expect(await cost("3 s")).toBe("$0.0100 shared call");
  });

  it("AC-38d: two periods with the same cost show it once; the status names each period", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([
      cell({ period_end: "2025-12-31", status: "needs_you" }), cell({ period_end: "2024-12-31", status: "accepted" }),
    ]));
    vi.spyOn(api, "getWalkthrough").mockResolvedValue({ passages: [] } as unknown as Walkthrough);
    render(<ArgusWalkthrough params={["r1"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "1 m 36 s" }));
    const panel = screen.getByRole("region", { name: "Steps of this value" });
    expect(within(panel).getByText("Cost").nextElementSibling?.textContent).toBe("$0.0035");
    expect(within(panel).getByText("Status").nextElementSibling?.textContent).toBe("2024: Accepted · 2025: Needs you");
  });

  it("a value whose walkthrough lists no passages shows a dash after Passages", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell()]));
    vi.spyOn(api, "getWalkthrough").mockResolvedValue({ passages: [] } as unknown as Walkthrough);
    render(<ArgusWalkthrough params={["r1"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "48 s" }));
    const panel = screen.getByRole("region", { name: "Steps of this value" });
    await waitFor(() => expect(within(panel).getByText("Passages").nextElementSibling?.textContent).toBe("—"));
  });

  it("AC-38, AC-38b: the panel lists twelve passages with their pages, then a link to the rest", async () => {
    vi.spyOn(api, "getRunWalkthrough").mockResolvedValue(run([cell({ status: "needs_you" })]));
    const get = vi.spyOn(api, "getWalkthrough").mockResolvedValue({
      passages: Array.from({ length: 15 }, (_, i) => pass(i + 1, i === 1 ? { page_start: 2, page_end: 3 } : i === 2 ? { page_start: null, page_end: null } : {})),
    } as unknown as Walkthrough);
    render(<ArgusWalkthrough params={["r1"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "48 s" }));
    const panel = screen.getByRole("region", { name: "Steps of this value" });
    expect(within(panel).getByText("Status").nextElementSibling?.textContent).toBe("Needs you");
    const lines = await waitFor(() => {
      const l = [...panel.querySelectorAll("ol.wt-passages > li")];
      expect(l).toHaveLength(12);
      return l.map((x) => x.textContent);
    });
    expect(get).toHaveBeenCalledWith("r1", "c1", { item: "capex", period_end: "2025-12-31" });
    expect(lines[0]).toBe("1 · p. 2 · Annual report · BM25 3.20");
    expect(lines[1]).toBe("2 · pp. 2–3 · Annual report · BM25 3.20");
    expect(lines[2]).toBe("3 · Annual report · BM25 3.20");
    const more = within(panel).getByRole("link", { name: "and 3 more" });
    expect(more.getAttribute("href")).toBe("#/argus/walkthrough/r1/c1/capex/2025-12-31");
  });
});

describe("one value: page lines", () => {
  const w = (extra: Partial<Walkthrough> = {}) => ({
    passages: [pass(1), pass(2, { page_start: 3, page_end: 3 }), pass(3, { pdf: null, page_start: null, page_end: null })],
    gate_dropped: [pass(4, { page_start: 1, page_end: 1 })], near_misses: [], retrieval: null, recorded: true, ...extra,
  }) as unknown as Walkthrough;

  it("AC-41, AC-42: a line starts with its pages; a passage without pages keeps today's line and has no Show page", () => {
    render(<Evidence w={w()} quotes={[]} />);
    fireEvent.click(screen.getByRole("button", { name: /Show the other 1 passages/ }));
    const lines = [...document.querySelectorAll("ol.wt-passages > li > p.wt-line")].map((p) => p.textContent);
    expect(lines[0]).toMatch(/^p\. 2 · 1 · Annual report · Capex · characters 10–15 · BM25 3\.20$/);
    expect(lines[1]).toMatch(/^p\. 3 · 2 · /);
    expect(lines[2]).toMatch(/^3 · Annual report · /);
    expect(screen.getAllByRole("button", { name: "Show page" })).toHaveLength(3); // passages 1 and 2, and the gate-dropped 4; passage 3 has no pdf
  });

  it("AC-40a, AC-40b: Show page opens the viewer under that line at its first page; opening another closes the first", async () => {
    render(<Evidence w={w()} quotes={["Capex was 1."]} />);
    fireEvent.click(screen.getByRole("button", { name: /Show the other 1 passages/ }));
    const buttons = screen.getAllByRole("button", { name: "Show page" });
    fireEvent.click(buttons[0]);
    let viewer = screen.getByRole("region", { name: "Page viewer" });
    expect(viewer.querySelector(".source-pagebar-page")?.textContent).toBe("p. 2 / 3");
    expect(viewer.closest("li")).toBe(buttons[0].closest("li"));
    await waitFor(() => expect(api.documentPageBoxes).toHaveBeenCalledWith(expect.stringContaining("/annual_report/r.pdf/raw"), 2, "Capex was 1."));
    fireEvent.click(buttons[1]);
    expect(screen.getAllByRole("region", { name: "Page viewer" })).toHaveLength(1);
    viewer = screen.getByRole("region", { name: "Page viewer" });
    expect(viewer.closest("li")).toBe(buttons[1].closest("li"));
    expect(viewer.querySelector(".source-pagebar-page")?.textContent).toBe("p. 3 / 3");
  });

  it("the thumbnails are the pages the document's passages start on, across all three lists", () => {
    render(<Evidence w={w()} quotes={[]} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Show page" })[0]);
    const strip = screen.getByRole("region", { name: "Page viewer" }).querySelector(".pdf-view-strip")!;
    expect([...strip.querySelectorAll("button")].map((b) => b.getAttribute("aria-label"))).toEqual(["Page 1", "Page 2", "Page 3"]);
  });
});
