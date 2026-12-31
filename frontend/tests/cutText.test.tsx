// Spec new-screens slice 8 (AC-38): the fold "How ARP cut the text" of a document page finds the stored text of the document and lists its passages.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { CutText } from "../src/features/data_hub/library/CutText";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const TEXT = "Intro of the report. Scope 3 emissions were reduced.";
const CUT = {
  summary: { passages: 2, short: 1, no_section: 0, empty_pages: [] },
  passages: [
    { index: 1, page_start: 1, page_end: 1, section: "Intro", chars: 20, char_start: 0, char_end: 20, speaker: null },
    { index: 2, page_start: 2, page_end: 2, section: "Climate", chars: 400, char_start: 21, char_end: 52, speaker: null },
  ],
};
let rows: { id: number; title: string | null; company_id: string | null; doc_type: string | null; filename: string | null }[];
let total: number;
let listed: string[];

beforeEach(() => {
  listed = [];
  rows = [{ id: 5, title: "Other", company_id: "RWE", doc_type: "annual_report", filename: "other.pdf" }, { id: 9, title: "Report 1", company_id: "RWE", doc_type: "annual_report", filename: "report.pdf" }];
  total = 2;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "http://x");
    if (url.pathname === "/api/documents/cache") { listed.push(url.search); return json({ documents: rows, total }); }
    if (url.pathname === "/api/documents/cache/9/passages") return json(CUT);
    if (url.pathname === "/api/documents/cache/9") return json({ full_text: TEXT });
    return json({ detail: "unexpected " + url.pathname });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });


function open(el: HTMLElement) { const d = el.closest("details")!; d.open = true; fireEvent(d, new Event("toggle")); }

it("reads nothing until the fold is opened, then finds the text by company, kind and file name and lists the passages", async () => {
  render(<CutText title="Report 1" fileUrl="/api/documents/RWE/annual_report/report.pdf/raw" pdf />);
  expect(listed).toEqual([]);
  open(screen.getByText("How ARP cut the text"));
  expect(await screen.findByText(/^2 passages/)).toBeTruthy();
  const second = screen.getByRole("button", { name: /#2\u2003p\. 2\u2003Climate/ });
  expect(screen.getByRole("button", { name: /#1/ }).textContent).toContain("short");
  fireEvent.click(second);
  expect(screen.getByText("Scope 3 emissions were reduced.", { exact: false })).toBeTruthy();
  expect(screen.getByRole("link", { name: /Open page 2/ })).toBeTruthy();
  fireEvent.click(second);
  expect(screen.queryByRole("link", { name: /Open page 2/ })).toBeNull();
});

it("finds the text by the title when the document has no file, and offers no page link without a PDF", async () => {
  render(<CutText title="Report 1" fileUrl={null} pdf={false} />);
  open(screen.getByText("How ARP cut the text"));
  fireEvent.click(await screen.findByRole("button", { name: /#2/ }));
  expect(screen.queryByRole("link", { name: /Open page/ })).toBeNull();
});

it("says there is nothing to show when ARP keeps no stored text, after looking through every page of the list", async () => {
  rows = [];
  total = 150;
  render(<CutText title="Missing" fileUrl={null} pdf={false} />);
  open(screen.getByText("How ARP cut the text"));
  expect(await screen.findByText(/keeps no stored text/)).toBeTruthy();
  await waitFor(() => expect(listed).toHaveLength(2)); // 150 rows are two pages of 100
});

it("offers to read again after a failure", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "down" }), { status: 500, headers: { "Content-Type": "application/json" } })));
  render(<CutText title="Report 1" fileUrl={null} pdf={false} />);
  open(screen.getByText("How ARP cut the text"));
  expect(await screen.findByRole("button", { name: /again|retry/i })).toBeTruthy();
});
