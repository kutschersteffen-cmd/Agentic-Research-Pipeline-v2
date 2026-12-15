// Spec legacy-screens-linear slice 4: the sources of the Data Library, the facts page and the report preview are the
// context panel's Source tab (AC-32 to AC-38). PanelHost stands in for the shell's panel.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { DataLibrary } from "../src/pages/DataLibrary";
import { Company } from "../src/pages/Company";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { useContext } from "react";
import { PanelSelectionContext, PanelShownContext } from "../src/lib/contextPanel";
import { PanelHost } from "./PanelHost";

/** The builder as the Agent page mounts it: its selection goes to the panel. */
function HostedBuilder() {
  return <ReportBuilder onOpen={() => undefined} onSelection={useContext(PanelSelectionContext)} />;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const panel = () => screen.queryByRole("complementary", { name: "Context" });
const noSourceInPage = () => expect(document.querySelector(".split-review, .source-panel:not(.ctx-panel *), .trail-panel:not(.ctx-panel *)")).toBeNull();

describe("Data Library", () => {
  it("AC-32/33/34: a field's source opens in the panel, Close source and Escape remove it", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "listKnownCompanies").mockResolvedValue({ companies: [{ company_id: "c1", name: "Acme", ticker: null }] } as never);
    vi.spyOn(api, "listDocuments").mockResolvedValue({ documents: [] } as never);
    const citation = { doc_id: "d", doc_type: "annual_report", quote: "ALPHA-TEXT-1", grounded: true, company_id: "c1", source_filename: "ar.pdf", source_url: null, page: null, sheet: null, match_method: "exact" };
    vi.spyOn(api, "getExtractionResultsForCompany").mockResolvedValue({ results: [{
      run_id: "r1", generated_at: "2026-12-01T00:00:00Z", overall_confidence: 0.9, needs_review: false,
      fields: [{ field_id: "f1", field_name: "Revenue", value: 5, unit: "EUR", confidence: 0.9, grounded: true, citations: [citation] }],
    }] } as never);
    render(<PanelHost><DataLibrary /></PanelHost>);
    fireEvent.click(screen.getByRole("button", { name: "By company" }));
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "c1" } });
    expect(panel()).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "view source" }));
    const ctx = panel()!;
    expect(within(ctx).getByRole("heading", { level: 2 }).textContent).toBe("ar.pdf");
    expect(ctx.querySelector(".source-excerpt")?.textContent).toContain("ALPHA-TEXT-1");
    expect(ctx.querySelector(".source-panel-header")).toBeNull();
    noSourceInPage();
    fireEvent.click(within(ctx).getByRole("button", { name: "Close source" }));
    expect(panel()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "view source" }));
    expect(panel()).not.toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(panel()).toBeNull();
  });
});

describe("Company facts page", () => {
  it("AC-37: a fact row opens its trail in the panel, headed by the field id", async () => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    const fact = { fact_id: 7, field_id: "Revenue", kind: "extracted", status: "approved", value: 5, unit: "EUR", period_end: "2025-12-31", basis: "annual", valid_from: "2026-01-01T00:00:00Z", source_name: "Run r1", source_kind: "extraction", citations: 1 };
    const trail = { fact_id: 7, company_id: "c1", field_id: "Revenue", period_end: "2025-12-31", basis: "annual", versions: [{
      fact_id: 7, status: "approved", valid_from: "2026-01-01T00:00:00Z", valid_to: null, superseded_by: null, value: 5, decisions: [], load: null,
      observation: { id: 1, source_kind: "extraction", value: 5, unit: "EUR", run_id: "r1", confidence: 0.9, route: null },
      citations: [{ title: "Report", page: 3, role: "primary", grounded: true, quote: "GAMMA-QUOTE-3", source_filename: null, source_url: null, company_id: "c1", doc_type: "annual_report" }],
    }] };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const u = String(input);
      if (u.includes("/trail")) return json(trail);
      if (u.includes("/risk-factors")) return json({ filing: null, risks: [] });
      if (u.includes("/transition")) return json({ in_scope: false, reason: "no" });
      if (u.includes("/simulated-esg")) return json([]);
      if (u.includes("/facts")) return json([fact]);
      return json({ id: "c1", name: "Acme", country: "DE", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [], identifiers: [], fact_counts: {}, open_review_items: 0, documents: 0, runs: 0, holders: [], holders_available: false });
    }));
    render(<PanelHost><Company companyRef="c1" /></PanelHost>);
    fireEvent.click(await screen.findByRole("button", { name: "Revenue" }));
    const ctx = await screen.findByRole("complementary", { name: "Context" });
    await waitFor(() => expect(within(ctx).getByRole("heading", { level: 2 }).textContent).toBe("Revenue"));
    expect(ctx.textContent).toContain("2025-12-31 · annual");
    expect(await within(ctx).findByText("GAMMA-QUOTE-3")).toBeTruthy();
    expect(within(ctx).queryAllByRole("heading", { level: 2 })).toHaveLength(1);
    noSourceInPage();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(panel()).toBeNull());
  });
});

describe("Presentations & Reports", () => {
  it("AC-38: Preview puts the page thumbnails in the panel", async () => {
    const report = { report_id: "rep1", title: "Q3 pack", status: "completed", created_at: "2026-12-01T00:00:00Z", output_formats: ["pptx"] };
    vi.spyOn(api, "listReports").mockResolvedValue({ reports: [report] } as never);
    vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [] } as never);
    vi.spyOn(api, "getReportPreview").mockResolvedValue({ page_count: 2 } as never);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new Blob(["x"]), { status: 200 })));
    const show = vi.fn();
    render(<PanelHost show={show}><HostedBuilder /></PanelHost>);
    fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
    expect(show).toHaveBeenLastCalledWith("source");
    const ctx = await screen.findByRole("complementary", { name: "Context" });
    expect(within(ctx).getByRole("heading", { level: 2 }).textContent).toBe("Preview — Q3 pack");
    await waitFor(() => expect(ctx.querySelectorAll(".preview-thumb")).toHaveLength(2));
    noSourceInPage();
    // the person closed the panel with its ×: the same Preview opens it again
    show.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(show).toHaveBeenCalledWith("source");
    fireEvent.click(within(panel()!).getByRole("button", { name: "Close source" }));
    expect(panel()).toBeNull();
  });
});

describe("Company facts page, panel closed with its ×", () => {
  it("clicking the open fact's row again opens the panel instead of clearing the source", async () => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    const fact = { fact_id: 7, field_id: "Revenue", kind: "extracted", status: "approved", value: 5, period_end: "2025-12-31", basis: "annual", canonical_value: null, canonical_unit: null, source_kind: "extraction", source_label: "Run r1", licence: null, conflicting_sources: false, valid_from: "2026-01-01T00:00:00Z", valid_to: null };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const u = String(input);
      if (u.includes("/trail")) return json({ fact_id: 7, company_id: "c1", field_id: "Revenue", period_end: "2025-12-31", basis: "annual", versions: [] });
      if (u.includes("/risk-factors")) return json({ filing: null, risks: [] });
      if (u.includes("/transition")) return json({ in_scope: false, reason: "no" });
      if (u.includes("/simulated-esg")) return json([]);
      if (u.includes("/facts")) return json([fact]);
      return json({ id: "c1", name: "Acme", country: "DE", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [], identifiers: [], fact_counts: {}, open_review_items: 0, documents: 0, runs: 0, holders: [], holders_available: false });
    }));
    const show = vi.fn();
    render(<PanelShownContext.Provider value={false}><PanelHost show={show}><Company companyRef="c1" /></PanelHost></PanelShownContext.Provider>);
    const row = await screen.findByRole("button", { name: "Revenue" });
    fireEvent.click(row);
    await screen.findByRole("complementary", { name: "Context" });
    show.mockClear();
    fireEvent.click(row);
    expect(show).toHaveBeenCalledWith("source");
    expect(panel()).not.toBeNull();
  });
});
