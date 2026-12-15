// Argus target state, slice 2 (spec argus-target-state): step 1 matched column, the documents by company with how each is read.
// Since research-workbench slice 5 the documents sit under the companies on step 1; the fixtures' `step: 2` only says how far the flow got.
// The Ask ARP cards of steps 1 and 2 are gone (Steffen, 2026-12-15): the server's /assist for them is no longer called.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ArgusFlow } from "../src/pages/ArgusFlow";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const company = (id: string, name: string) => ({ company_id: id, name });
const row = (id: string, name: string, problem: string | null) => ({ company_id: id, central_id: null, name, identifiers: {}, master_identifiers: {}, sector: null, country: null,
  problem, extracted_before: null, documents: 0, document_types: [] });
const file = (id: string, name: string, over: Record<string, unknown> = {}) => ({ key: `${id}:a`, company_id: id, company_name: name, doc_type: "10-K", filename: `${id}.pdf`, year: 2025,
  source: "upload", check: "✓ ok", passes: true, state: "kept", raw_url: "/raw", page_url: null, duplicate_of: null, pages: 120, scanned_pages: 34, ...over });
const base = { flow_id: "f1", step: 1, created_at: "2026-11-30", updated_at: "2026-11-30", started_by: "u1", started_by_name: "A", identity_run_id: null, source: "filings",
  companies: [company("eon", "E.ON SE"), company("nuc", "Nucor Corp")], rows: [row("eon", "E.ON SE", "Two issuers match"), row("nuc", "Nucor Corp", null)], files: [], repeat: {}, repeat_rows: [], schema_choice: null, settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: null } };

const calls: { path: string; body: string | null }[] = [];
function stub(flow: Record<string, unknown>) {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(url, "http://x").pathname;
    calls.push({ path, body: (init?.body as string | undefined) ?? null });
    if (path === "/api/argus/flows/f1") return json(flow);
    if (path === "/api/argus/flows/f1/documents/find" || path === "/api/argus/flows/f1/files") return json(flow);
    if (path.startsWith("/api/")) return json({});
    return json({ detail: "unrouted" }, 500);
  }));
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Argus step 1", () => {
  it("has a Matched column, and Edit opens the row's form", async () => {
    stub(base);
    render(<ArgusFlow flowId="f1" param="1" />);
    const table = await screen.findByRole("table", { name: "Companies" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toContain("Matched");
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("● Two issuers match")).toBeTruthy();
    expect(rows[1].className).toContain("argus-row-issue");
    expect(within(rows[2]).getByText("✓ one issuer")).toBeTruthy();
    fireEvent.click(within(rows[1]).getByRole("button", { name: "Edit E.ON SE" }));
    expect(await screen.findByRole("form", { name: "Edit E.ON SE" })).toBeTruthy();
  });

  it("shows no Ask ARP card and does not ask the server for one", async () => {
    stub(base);
    render(<ArgusFlow flowId="f1" param="1" />);
    await screen.findByRole("table", { name: "Companies" });
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
    expect(calls.some((c) => c.path.endsWith("/assist"))).toBe(false);
  });
});

describe("Argus step 1 documents", () => {
  const two = { ...base, source: "upload", step: 2, rows: [row("eon", "E.ON SE", null), row("nuc", "Nucor Corp", null)],
    files: [file("eon", "E.ON SE"), file("eon", "E.ON SE", { key: "eon:b", filename: "b.pdf", pages: 10, scanned_pages: 0 }), file("x", "X", { key: "x", filename: "x.xlsx", pages: null, scanned_pages: null })] };

  it("lists each company's files as line items with how they are read, links the Research Desk and finds one company", async () => {
    stub(two);
    render(<ArgusFlow flowId="f1" param="1" />);
    const list = await screen.findByRole("list", { name: "Documents by company" });
    const eon = within(list).getAllByRole("listitem")[0];
    expect(within(eon).getByText(/scanned, 34 pages need OCR/)).toBeTruthy();
    expect(within(eon).getByText(/born-digital/)).toBeTruthy();
    expect(within(eon).queryByRole("button", { name: /Find E.ON SE/ })).toBeNull(); // it has a usable file: no actions
    expect(screen.queryByRole("table", { name: "Files" })).toBeNull();
    expect(screen.getByRole("link", { name: "Ask these documents in Research Desk →" }).getAttribute("href")).toBe("#/argus/desk?flow=f1");
    fireEvent.click(screen.getByRole("button", { name: "Find Nucor Corp in filings" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/documents/find"))?.body).toBe(JSON.stringify({ company_id: "nuc" })));
    expect(calls.find((c) => c.path === "/api/argus/flows/f1" && c.body)?.body).toBe(JSON.stringify({ source: "filings" })); // the search reads the flow's source
  });

  it("says 1 page needs OCR for a single scanned page, and has no Research Desk link without files", async () => {
    stub({ ...two, files: [file("eon", "E.ON SE", { scanned_pages: 1 })] });
    const { unmount } = render(<ArgusFlow flowId="f1" param="1" />);
    expect(await screen.findByText(/scanned, 1 page needs OCR/)).toBeTruthy();
    unmount();
    stub({ ...two, files: [] });
    render(<ArgusFlow flowId="f1" param="1" />);
    await screen.findAllByText("No document yet.");
    expect(screen.queryByRole("link", { name: /Research Desk/ })).toBeNull();
  });

  it("Keep is a checkbox that keeps or removes the file", async () => {
    stub({ ...two, files: [file("eon", "E.ON SE", { state: null })] });
    render(<ArgusFlow flowId="f1" param="1" />);
    const keep = (await screen.findByRole("checkbox", { name: "Keep" })) as HTMLInputElement;
    expect(keep.checked).toBe(false);
    fireEvent.click(keep);
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/files"))?.body).toContain('"state":"kept"'));
  });
});
