// Argus target state, slice 5 (spec argus-target-state): the full-page source viewer.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ArgusSource } from "../src/pages/ArgusSource";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const field = (id: string): ExtractedField => ({ field_id: id, field_name: id, value: 12, citations: [], confidence: 0.9, grounded: true, conflicting_sources: false,
  value_state: "found", period_end: "2025-12-31" }) as ExtractedField;
const RECORDS = [{ company_id: "c1", issuer_key: "kc1", ticker: null, name: "Alpha AG", schema_id: "s", run_id: "run1", fields: [field("capex")], overall_confidence: 0.9, needs_review: false, generated_at: "" } as ExtractionRecord];
const KEY = "kc1:capex:2025-12-31";
const flow = { flow_id: "f1", run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;
const found = { doc_id: "d1", doc_type: "10-K", company_id: "c1", source_filename: "ar.pdf", title: "Annual report", pages: 309, used_page: 102, passages: [
  { page: 102, score: 0.91, used: true, quote: "Capex 12" }, { page: 101, score: 0.74, used: false, quote: "Capex of 11" }, { page: 54, score: 0.52, used: false, quote: "x" }, { page: 309, score: 0.41, used: false, quote: "y" }] };

beforeEach(() => {
  window.location.hash = "";
  sessionStorage.clear();
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getItemContext").mockResolvedValue({ item: { item_key: KEY, kind: "value", run_id: "run1", payload: { company_id: "c1" } }, value: RECORDS[0].fields[0] } as never);
  vi.spyOn(api, "getItemPassages").mockResolvedValue(found as never);
  vi.spyOn(api, "getItemSource").mockImplementation(async (_r, _k, _d, page) => ({ doc_id: "d1", page, pages: 309, page_start: 0, page_text: `Page ${page}: capex here, capex there, CAPEX again.` }) as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const setup = async () => {
  render(<ArgusSource flow={flow} itemKey={KEY} />);
  await screen.findByRole("complementary", { name: "Passages found" });
};

describe("source page", () => {
  it("lists the passages found, the used one first, and opens on its page", async () => {
    await setup();
    const list = screen.getByRole("complementary", { name: "Passages found" });
    expect(list.querySelector("h2")?.textContent).toBe("Passages found 4");
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(["p. 102\u2003score 0.91\u2003used", "p. 101\u2003score 0.74", "p. 54\u2003score 0.52", "p. 309\u2003score 0.41"]);
    expect(await screen.findByText("p. 102 / 309")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Next page" })).toBeTruthy();
  });

  it("zooms in steps of 10 between 50 and 200 percent", async () => {
    await setup();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByText("130 %")).toBeTruthy();
    for (let i = 0; i < 20; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(screen.getByText("50 %")).toBeTruthy();
    for (let i = 0; i < 20; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByText("200 %")).toBeTruthy();
  });

  it("counts the matches of a search and wraps round with Enter", async () => {
    vi.spyOn(api, "searchItemDocument").mockResolvedValue({ matches: [{ page: 102, offset: 8 }, { page: 102, offset: 22 }, { page: 120, offset: 3 }] });
    await setup();
    const input = screen.getByLabelText("Search the document");
    fireEvent.change(input, { target: { value: "capex" } });
    expect(await screen.findByText("1 of 3")).toBeTruthy();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByText("2 of 3")).toBeTruthy();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByText("3 of 3")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("p. 120 / 309")).toBeTruthy());
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByText("1 of 3")).toBeTruthy();
  });

  it("picking a passage shows its page and no button that leads to the unrouted Detail page", async () => {
    await setup();
    fireEvent.click(screen.getByRole("button", { name: "p. 101\u2003score 0.74" }));
    expect(await screen.findByText("p. 101 / 309")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Use this passage instead" })).toBeNull();
  });

  it("a page that holds no passage has nothing to box, so no 'could not be located' line", async () => {
    const boxes = vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] });
    await setup();
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("p. 103 / 309")).toBeTruthy();
    await new Promise((r) => setTimeout(r, 400));
    expect(boxes).not.toHaveBeenCalledWith(expect.anything(), 103, expect.anything());
    expect(screen.queryByText(/could not be located/)).toBeNull();
  });

  it("AC-26: a PDF opens on the page image; Show text swaps it for the page text and keeps page and zoom", async () => {
    await setup();
    expect(screen.getByRole("region", { name: "Page viewer" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    fireEvent.click(screen.getByRole("button", { name: "Show text" }));
    expect(await screen.findByText(/Page 102: capex here/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Page viewer" })).toBeNull();
    expect(screen.getByText("p. 102 / 309")).toBeTruthy();
    expect(screen.getByText("120 %")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show page" }));
    expect(screen.getByRole("region", { name: "Page viewer" })).toBeTruthy();
  });

  it("a search in an HTML filing steps through its text, and the page comes back after it", async () => {
    vi.spyOn(api, "getItemPassages").mockResolvedValue({ ...found, source_filename: "ar.htm" } as never);
    vi.spyOn(api, "searchItemDocument").mockResolvedValue({ matches: [{ page: 102, offset: 8 }, { page: 120, offset: 3 }] });
    render(<QueryClientProvider client={createQueryClient()}><ArgusSource flow={flow} itemKey={KEY} /></QueryClientProvider>);
    expect(await screen.findByRole("button", { name: "Show text" })).toBeTruthy();
    expect(screen.queryByText(/capex here/)).toBeNull();
    const input = screen.getByLabelText("Search the document");
    fireEvent.change(input, { target: { value: "capex" } });
    expect(await screen.findByText("1 of 2")).toBeTruthy();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(await screen.findByText("p. 120 / 309")).toBeTruthy();
    fireEvent.change(input, { target: { value: "" } });
    expect(await screen.findByRole("button", { name: "Show text" })).toBeTruthy();
  });

  it("AC-27: a document without pages (Word, Excel) shows the text only, without the toggle", async () => {
    vi.spyOn(api, "getItemPassages").mockResolvedValue({ ...found, source_filename: "ar.docx" } as never);
    await setup();
    expect(await screen.findByText(/Page 102: capex here/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Page viewer" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Show page" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Show text" })).toBeNull();
  });

  it("AC-27b: the back link goes to the item on the Review screen", async () => {
    await setup();
    expect(screen.getByRole("link", { name: "← Value" }).getAttribute("href")).toBe(`#/argus/review/run1/${encodeURIComponent(KEY)}`);
  });
});
