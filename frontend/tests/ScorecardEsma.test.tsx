import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BLANK_FIELDS, type Fields } from "../src/lib/frameworks";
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
      components: [],
      rules: [],
      actions: [],
    }),
  },
  };
});

vi.mock("../src/lib/referenceLibrary", () => ({
  referenceLibraryApi: {
    whatIf: vi.fn().mockResolvedValue({
      architecture: "pillar",
      paradigm: "weighted",
      final_score: 74,
      grade: "B",
      scale_min: 0,
      scale_max: 100,
      scale_unit: "%",
      next_band_gap: 1,
      mandatory_breaches: ["DNSH Climate"],
      flat_matrix: [],
      staged_staircase: [
        { stage: 1, passed: 2, total: 2, pct: 100, unlocked: true, blockers: [] },
        { stage: 2, passed: 1, total: 2, pct: 50, unlocked: false, blockers: ["TPI MQ-4"] },
      ],
      paradigm_comparison: [
        { paradigm: "weighted", score: 74, grade: "B", note: "Arithmetic mean" },
        { paradigm: "ladder", score: 70, grade: "B", note: "Gated ceiling" },
      ],
      glass_box_trace: ["Multi-Pillar (weighted): 74.00 -> B"],
    }),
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
  it("runs ephemeral What-If overrides, handles invalid JSON, prints, and renders Stress Test, Staircase & Trace", async () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TryOnCompany frameworkId="fw_climate_transition" scoring={BLANK_FIELDS.scoring} />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("option", { name: "RWE AG" })).toBeTruthy();
    });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "isin_DE0007037129" } });

    fireEvent.click(screen.getByRole("button", { name: /Print \/ PDF/i }));
    expect(printSpy).toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /Glass-Box What-If/i }));
    const textarea = screen.getByLabelText(/What-If JSON overrides/i);
    fireEvent.change(textarea, { target: { value: "{bad json" } });
    fireEvent.click(screen.getByRole("button", { name: /Run What-If/i }));
    expect(screen.getByRole("alert").textContent).toMatch(/valid JSON/i);

    fireEvent.change(textarea, { target: { value: '{"ambition": 90}' } });
    fireEvent.click(screen.getByRole("button", { name: /Run What-If/i }));

    await waitFor(() => {
      expect(screen.getByRole("table", { name: /5-Paradigm Stress Test/i })).toBeTruthy();
      expect(screen.getByText(/Mandatory breaches: DNSH Climate/i)).toBeTruthy();
      expect(screen.getByText(/Stage 2: 1\/2 \(50%\)/i)).toBeTruthy();
      expect(screen.getByText(/Multi-Pillar \(weighted\): 74\.00 -> B/i)).toBeTruthy();
    });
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
