// Argus step 1 documents: a company without a usable file shows Find in filings, Filings + websites and Upload file; a company with one shows none.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ArgusDocuments } from "../src/pages/ArgusDocuments";
import type { ArgusFlow } from "../src/types";

const file = (key: string, company_id: string, filename: string, state: "kept" | "removed" | null = null) => ({
  key, company_id, company_name: company_id, doc_type: "10-K", filename, source: "upload", year: 2025, passes: true, check: "ok", state, duplicate_of: null,
});
const flow = {
  flow_id: "f1",
  source: "upload",
  reporting_year: 2025,
  discovery: null,
  companies: [{ company_id: "a", name: "Alpha AG" }, { company_id: "b", name: "Beta plc" }, { company_id: "c", name: "Gamma SA" }],
  files: [file("k1", "a", "alpha-2025.pdf"), file("k2", "c", "gamma-old.pdf", "removed")],
} as unknown as ArgusFlow;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const lines = () => within(screen.getByRole("list", { name: "Documents by company" })).getAllByRole("listitem").filter((li) => li.className.includes("docs-company"));

describe("Argus step 1 documents without a usable file", () => {
  it("lists every company with its files, and offers a search only to a company without a usable one", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(<ArgusDocuments flow={flow} busy={false} act={() => {}} refresh={() => {}} />);
    const [alpha, beta, gamma] = lines();
    expect(alpha.textContent).toContain("alpha-2025.pdf");
    expect(within(alpha).queryByRole("button", { name: /Find/ })).toBeNull(); // it has a usable file: no search, only a quiet way to add another
    expect(within(alpha).getByRole("button", { name: "Add another file for Alpha AG" })).toBeTruthy();
    expect(beta.textContent).toContain("No document yet.");
    expect(within(beta).getByRole("button", { name: "Upload file for Beta plc" })).toBeTruthy();
    expect(within(beta).getByRole("button", { name: "Find Beta plc in filings" })).toBeTruthy();
    expect(within(beta).getByRole("button", { name: "Find Beta plc in filings and websites" })).toBeTruthy();
    // a file the user removed is not usable either
    expect(gamma.textContent).toContain("gamma-old.pdf");
    expect(within(gamma).getByRole("button", { name: "Upload file for Gamma SA" })).toBeTruthy();
  });

  it("uploads the chosen file for that company with the chosen type", () => {
    const calls: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push([String(input instanceof Request ? input.url : input), init?.method]);
      return new Response("{}", { status: 500 });
    }));
    const act = vi.fn((fn: () => Promise<unknown>) => void fn().catch(() => {}));
    render(<ArgusDocuments flow={flow} busy={false} act={act} refresh={() => {}} />);
    const input = screen.getByLabelText("Beta plc", { exact: true }) as HTMLInputElement;
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: "Upload file for Beta plc" }));
    expect(click).toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/^Type of uploaded files/), { target: { value: "sustainability_report" } });
    fireEvent.change(input, { target: { files: [new File(["x"], "beta.pdf", { type: "application/pdf" })] } });
    expect(act).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(calls)).toContain("/documents");
  });

  it("offers one search for all companies when several have no file, and disables the buttons while busy", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(<ArgusDocuments flow={flow} busy act={() => {}} refresh={() => {}} />);
    expect(screen.getByRole("button", { name: "Find all in filings" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Upload file for Beta plc" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Find Beta plc in filings" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
