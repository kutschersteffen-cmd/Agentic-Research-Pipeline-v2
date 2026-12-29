// Audit package, slice 2 (spec audit-package): the links to the package of one value and of one run.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../src/api/client";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { FactTrailPanel } from "../src/pages/company/FactTrailPanel";
import { createQueryClient } from "../src/lib/queryClient";
import type { FactTrail } from "../src/types";

const version = (fact_id: number, observationId: number, valid_to: string | null) => ({
  fact_id, citations: [], calls: [], calls_state: "none", decisions: [], published: [], load: null, status: "approved", superseded_by: null, valid_from: "2026-12-05T08:00:00Z", valid_to,
  value: 1, observation: { id: observationId, source_kind: "extraction", value: 1, unit: null, run_id: "R", confidence: null, route: null },
});
const trail = { basis: "", company_id: "c", fact_id: 3, field_id: "scope1_emissions", period_end: "2025-12-31",
  versions: [version(2, 21, "2026-12-06T08:00:00Z"), version(3, 22, null)] } as unknown as FactTrail;

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("audit package links", () => {
  it("builds the two URLs next to the CSV one", () => {
    expect(api.auditPackageObservationUrl(7)).toMatch(/\/api\/observations\/7\/audit-package\.zip$/);
    expect(api.auditPackageRunUrl("run a")).toMatch(/\/api\/runs\/run%20a\/audit-package\.zip$/);
  });

  it("the fact trail offers a package link for each version, newest first", () => {
    Element.prototype.scrollIntoView = vi.fn();
    render(<FactTrailPanel trail={trail} error="" onClose={() => {}} onOpenCitation={() => {}} />);
    const links = screen.getAllByRole("link", { name: "Audit package" });
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      expect.stringMatching(/\/observations\/22\/audit-package\.zip$/), expect.stringMatching(/\/observations\/21\/audit-package\.zip$/)]);
    expect(links[0].className).toBe("link-button");
  });

  it("a refused download shows the server's reason next to the link", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Requires role 'analyst' or higher" }), { status: 403, headers: { "Content-Type": "application/json" } })));
    render(<FactTrailPanel trail={trail} error="" onClose={() => {}} onOpenCitation={() => {}} />);
    fireEvent.click(screen.getAllByRole("link", { name: "Audit package" })[0]);
    expect((await screen.findByRole("alert")).textContent).toContain("Requires role 'analyst' or higher");
  });

  it("the run page's More menu holds the run's package, Run review and the export, after the inspector link", async () => {
    const run = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z",
      params: { schema_name: "S" }, company_count: 1, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0 };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
      const body = path === "/api/runs" ? { runs: [run] } : path === "/api/runs/R/progress" ? { companies: [] } : path === "/api/review/items" ? { items: [] } : [];
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter><ArgusRunPage runId="R" /></MemoryRouter>
      </QueryClientProvider>,
    );
    const more = await screen.findByRole("button", { name: "More" });
    expect(screen.queryByRole("link", { name: "Download audit package" })).toBeNull();
    fireEvent.click(more);
    const link = screen.getByRole("link", { name: "Download audit package" });
    await waitFor(() => expect(screen.getByRole("link", { name: "Run review" })).toBeTruthy());
    const names = screen.getAllByRole("link").map((a) => a.textContent).filter((t) => ["Continue to inspector", "Download audit package", "Run review", "Export values (CSV)"].includes(t ?? ""));
    expect(names).toEqual(["Continue to inspector", "Download audit package", "Run review", "Export values (CSV)"]);
    expect(link.getAttribute("href")).toMatch(/\/api\/runs\/R\/audit-package\.zip$/);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "More" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(more));
  });
});
