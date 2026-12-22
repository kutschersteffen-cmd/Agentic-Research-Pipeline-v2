import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BLANK_FIELDS, type Fields } from "../src/lib/frameworks";
import { assessApi } from "../src/lib/frameworkAssess";
import { TryOnCompany } from "../src/pages/transition/TryOnCompany";
import { RatifyStep } from "../src/pages/transition/frameworks/RatifyStep";

vi.mock("../src/lib/frameworkAssess", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../src/lib/frameworkAssess")>();
  return {
    ...actual,
    assessApi: {
      companies: vi.fn().mockResolvedValue({
        framework_id: "fw_climate_transition",
        version: 1,
        companies: [{ issuer_ref: "isin_DE0007037129", company: "RWE AG" }],
      }),
    tryScoring: vi.fn().mockResolvedValue({
      issuer_ref: "isin_DE0007037129",
      company: "RWE AG",
      sector: "Power",
      region: "EU",
      credibility: 78,
      credibility_tier: "Advanced",
      feasibility: 65,
      feasibility_tier: "Moderate",
      blocked_share_pct: 10,
      pillars: { regulation: "supports", technology: "partly", demand: "supports", economics: "partly", any_pillar: "partly" },
      final_score: 70,
      capped: true,
      grade: "B",
      stewardiq_grade: null,
      conclusion: "Credible, execution constrained",
      provisional: false,
      components: [{ id: "ambition", name: "Ambition", weight: 50, score: 60 }, { id: "levers", name: "Levers", weight: 50, score: null }],
      rules: [{ index: 0, text: "Any pillar = Blocks → Cap the score at 55", fired: true, score_before: 78, score_after: 55 }],
      actions: [],
    }),
  },
  };
});

vi.mock("../src/lib/referenceLibrary", () => ({
  referenceLibraryApi: {
    specMdUrl: (id: string) => `/api/design-studio/frameworks/${id}/spec.md`,
    reportMdUrl: (id: string, ref: string) => `/api/design-studio/frameworks/${id}/companies/${ref}/report.md`,
  },
}));

function RatifyHarness() {
  const [fields, setFields] = useState<Fields>({
    ...BLANK_FIELDS,
    name: "Transition v2",
    esma_disclosures: {
      objective: "Assess 1.5C alignment",
      methodology_version: "v2.0",
      data_sources: "CSRD filings",
      limitations: "",
      update_frequency: "",
      conflict_statement: "",
    },
  });
  return (
    <RatifyStep
      fields={fields}
      version={null}
      me={{ user_id: "u1", name: "Analyst", role: "analyst", email: "a@b.com" }}
      schemaName="transition_plan_indicators"
      busy={false}
      error={null}
      act={() => {}}
      set={(patch) => setFields((prev) => ({ ...prev, ...patch }))}
      locked={false}
    />
  );
}

describe("PR 4 — Glass-Box What-If Scorecard & ESMA Annex III Governance", () => {
  it("runs a what-if on the chosen company with the typed component scores and prints", async () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const scoring = {
      ...BLANK_FIELDS.scoring,
      components: [{ id: "ambition", name: "Ambition", weight: 50, metrics: [] }, { id: "levers", name: "Levers", weight: 50, metrics: [] }],
    };
    render(
      <QueryClientProvider client={qc}>
        <TryOnCompany frameworkId="fw_climate_transition" scoring={scoring} />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("option", { name: "RWE AG" })).toBeTruthy();
    });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "isin_DE0007037129" } });
    await waitFor(() => expect(screen.getByLabelText("Score")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /Print \/ PDF/i }));
    expect(printSpy).toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Glass-Box What-If/i }));
    expect(screen.queryByLabelText(/JSON/i)).toBeNull();
    expect((screen.getByLabelText("Ambition score") as HTMLInputElement).value).toBe("60");
    expect((screen.getByLabelText("Levers score") as HTMLInputElement).value).toBe("");
    fireEvent.change(screen.getByLabelText("Ambition score"), { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: /Run What-If/i }));

    await waitFor(() => expect(screen.getByLabelText("What-If result")).toBeTruthy());
    expect(vi.mocked(assessApi.tryScoring)).toHaveBeenLastCalledWith("fw_climate_transition", "isin_DE0007037129", scoring, { ambition: 90 });
    expect(screen.getByLabelText("What-If result").textContent).toContain("RWE AG: Credibility 78.0 · Final 70.0 · Grade B");
    expect(screen.getByLabelText("What-If rules").textContent).toBe("Any pillar = Blocks → Cap the score at 55 fired");
    printSpy.mockRestore();
  });

  it("tracks ESMA Annex III disclosure readiness dynamically from 50% to 100%", () => {
    render(<RatifyHarness />);
    expect(screen.getByRole("progressbar", { name: /ESMA Annex III readiness/i }).getAttribute("aria-valuenow")).toBe("50");

    fireEvent.change(screen.getByLabelText("Limitations & Assumptions"), { target: { value: "Scope 3 proxy" } });
    fireEvent.change(screen.getByLabelText("Review & Update Frequency"), { target: { value: "Annual" } });
    fireEvent.change(screen.getByLabelText("Conflicts of Interest"), { target: { value: "Independent" } });

    expect(screen.getByRole("progressbar", { name: /ESMA Annex III readiness/i }).getAttribute("aria-valuenow")).toBe("100");
  });
});
