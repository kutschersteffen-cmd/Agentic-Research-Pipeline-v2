// Theme Lab unified Slice 1 (AC-8, AC-9, ThemeNew prefill).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { funnelCounts } from "../src/lib/matchFunnel";
import { ThemeGraphSchema } from "../src/components/ThemeGraphSchema";
import { ThemeNew } from "../src/pages/ThemeNew";
import { PanelHost } from "./PanelHost";
import type { CompanyMatch } from "../src/types";

const Path = () => <output data-testid="path">{useLocation().pathname}</output>;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const makeMatch = (id: string, verdict: CompanyMatch["verdict"], flagged = false): CompanyMatch => ({
  company_id: id,
  name: `Issuer ${id}`,
  ticker: null,
  activity_id: "a1",
  activity_name: "Electrolysis",
  verdict,
  exposure_estimate: verdict === "include" ? "significant" : "none",
  confidence: 0.85,
  adjudicator_rationale: "Verified.",
  citations: [],
  flagged_for_review: flagged,
  generated_at: "2026-12-19T00:00:00Z",
});

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("AC-9: funnelCounts Kept counter excludes non-include verdicts", () => {
  it("counts 2 include, 1 exclude, 1 uncertain as Kept = 2 (never 4)", () => {
    const results = [
      makeMatch("c1", "include", false),
      makeMatch("c2", "include", true),
      makeMatch("c3", "exclude", false),
      makeMatch("c4", "uncertain", true),
    ];
    const counts = funnelCounts({
      manifest: { company_count: 10, completed_count: 8 },
      results,
      layers: 2,
      pending: 2,
    });
    expect(counts.Kept).toBe(2);
    expect(counts["Auto-accepted"]).toBe(1);
    expect(counts.Review).toBe(2);
  });
});

describe("AC-8: ThemeGraphSchema links to the Schema Workbench and makes a draft there", () => {
  const previewPayload = {
    taxonomy_id: "tax_h2",
    version: 1,
    activities: [
      {
        node_id: "n_elec",
        name: "PEM electrolyser stack",
        field_count: 16,
        words: ["PEM stack", "bipolar plate"],
        fields: [{ field_id: "f1", name: "PEM electrolyser stack: Revenue", data_type: "percentage" }],
      },
    ],
    left_out: [],
  };

  it("shows Open in Schema Workbench link, makes a draft of the chosen metrics and opens it", async () => {
    vi.spyOn(api, "getTaxonomySchema").mockResolvedValue({
      schema_id: "sch_h2_v1",
      name: "Clean Hydrogen",
      fields: [],
      version: 1,
      release_flag: true,
      created_at: "2026-12-19T00:00:00Z",
    } as never);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(previewPayload)));

    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter><ThemeGraphSchema taxonomyId="tax_h2" version={1} /><Path /></MemoryRouter>
      </QueryClientProvider>,
    );

    const link = await screen.findByRole("link", { name: "Open in Schema Workbench" });
    expect(link.getAttribute("href")).toBe("#/transition/workbench/sch_h2_v1");

    const summary = screen.getByText(/Prepare Workbench proposal · PEM electrolyser stack/);
    fireEvent.click(summary);

    const textarea = screen.getByLabelText("Additional search terms, one per line") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "PEM stack\nbipolar plate\niridium catalyst" } });

    const revCheckbox = screen.getByLabelText("Revenue");
    const capCheckbox = screen.getByLabelText("Production capacity");
    const bomCheckbox = screen.getByLabelText("Bill of materials input");
    const capexCheckbox = screen.getByLabelText("Capital expenditure");
    const openBtn = screen.getByRole("button", { name: "Open draft in Schema Workbench" }) as HTMLButtonElement;
    expect(openBtn.disabled).toBe(true);

    fireEvent.click(revCheckbox);
    fireEvent.click(capCheckbox);
    fireEvent.click(bomCheckbox);
    fireEvent.click(capexCheckbox);
    // Uncheck Capital expenditure to verify removal branch
    fireEvent.click(capexCheckbox);
    expect(openBtn.disabled).toBe(false);

    const register = vi.spyOn(api, "registerSchema").mockRejectedValueOnce(new Error("503: The database is busy."));
    fireEvent.click(openBtn);
    expect((await screen.findByRole("alert")).textContent).toContain("The database is busy.");
    register.mockImplementation(async (sent) => sent);
    fireEvent.click(openBtn);
    await waitFor(() => expect(register).toHaveBeenCalledTimes(2));
    const draft = register.mock.calls[1][0];
    expect(draft.release_flag).toBe(false);
    expect(draft.fields.map((f) => f.data_type)).toEqual(["currency_amount", "number", "string"]);
    expect(draft.fields[0].graph_keywords).toEqual(["PEM stack", "bipolar plate"]);
    expect(draft.fields[0].seed_keywords).toContain("iridium catalyst");
    expect(draft.fields[0].search_queries).toEqual(["Revenue for PEM electrolyser stack"]);

    await waitFor(() => expect(screen.getByTestId("path").textContent).toBe(`/transition/workbench/${draft.schema_id}`));
  });

  it("rethrows non-404/409 taxonomy schema errors without crashing the preview", async () => {
    vi.spyOn(api, "getTaxonomySchema").mockRejectedValue(new Error("500 Internal Server Error"));
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json(previewPayload)));

    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter><ThemeGraphSchema taxonomyId="tax_h2" version={1} /><Path /></MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Fields this graph would give an extraction schema")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Create in Schema Workbench" })).toBeTruthy();
  });
});

describe("ThemeNew query and prop prefill", () => {
  it("prefills theme name from URL hash query parameter", async () => {
    window.location.hash = "#/rdLab/new?name=Grid%20Modernization";
    vi.spyOn(api, "getEmergingThemesRadar").mockResolvedValue({ periods: [], companies: [], themes: [] } as never);
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);

    render(
      <QueryClientProvider client={createQueryClient()}>
        <PanelHost>
          <ThemeNew />
        </PanelHost>
      </QueryClientProvider>,
    );

    const input = screen.getByLabelText("Theme name") as HTMLInputElement;
    expect(input.value).toBe("Grid Modernization");
  });
});
