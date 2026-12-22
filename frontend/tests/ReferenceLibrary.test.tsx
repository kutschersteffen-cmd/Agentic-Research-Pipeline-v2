import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PanelHost } from "./PanelHost";
import { ReferenceLibrary } from "../src/pages/transition/ReferenceLibrary";
import { referenceLibraryApi } from "../src/lib/referenceLibrary";

vi.mock("../src/lib/referenceLibrary", () => ({
  referenceLibraryApi: {
    getLibrary: vi.fn().mockResolvedValue({
      total_frameworks: 7,
      total_indicators: 127,
      frameworks: [
        {
          id: "TPI",
          name: "Transition Pathway Initiative",
          short: "TPI",
          body: "TPI Centre",
          jurisdiction: "Global",
          status: "Investor Benchmark",
          domain: "Climate",
          version: "MQ v6.0",
          docTitle: "TPI MQ v6.0",
          docUrl: "",
          structure: "Levels 0-6",
          summary: "Assesses corporate climate management quality.",
          crosswalks: ["TPT", "TCFD"],
          aggregationRule: "Non-compensatory staircase",
          evidencePolicy: "Public disclosures only",
          methodologySummary: "Strict binary Yes/No staircase.",
        },
      ],
      indicators: [
        {
          code: "TPI MQ-1",
          fw: "TPI",
          domain: "Climate",
          pillar: "MQ Level 0–1",
          key: "tpi_mq_01",
          name: "Acknowledges Climate Change as a Significant Business Issue",
          type: "boolean",
          unit: "bool",
          passOp: "==",
          passValue: true,
          mandatory: true,
          formula: "Level 0 gate",
          mapsTo: "TCFD Strat-a",
          assessmentQuestion: "Does the company acknowledge climate change?",
          scoringCriteria: "Binary Yes/No on public filings",
          levelGate: "Level 0 -> 1",
          evidenceSources: "Annual report or sustainability report",
          edgeCases: "Boilerplate without materiality fails.",
          regulatoryRefs: "IFRS S2",
        },
      ],
      guides: {
        EU_TAX: {
          title: "EU Taxonomy Overview",
          anchor: "Regulation (EU) 2020/852",
          overview: "Science-based classification system.",
          concepts: [["Taxonomy-Aligned", "Meets TSC + DNSH + Art. 18 Minimum Safeguards."]],
          workflow: ["1. Screen eligibility", "2. Verify TSC & DNSH"],
          pitfalls: ["NACE codes are indicative only."],
        },
      },
    }),
    getEuTaxonomy: vi.fn().mockResolvedValue({
      total: 242,
      objectives: ["BIO", "CCA", "CCM", "CE", "PPC", "WTR"],
      sectors: ["Energy", "Manufacturing"],
      activities: [
        {
          id: 516,
          actId: 356,
          name: "Electricity generation using solar photovoltaic technology",
          sector: "Energy",
          obj: "CCM",
          objName: "Climate Change Mitigation",
          nace: ["D35.11"],
          actType: "Own performance",
          desc: "Construction or operation of solar PV facilities.",
          tsc: "Activity complies with substantial contribution criteria.",
          dnsh: { CCA: "Climate risk and vulnerability assessment completed." },
        },
      ],
    }),
    getCrosswalk: vi.fn().mockResolvedValue({
      total: 1,
      edges: [
        {
          source_code: "TPI MQ-1",
          source_fw: "TPI",
          source_name: "Acknowledges Climate Change",
          target_ref: "TCFD Strat-a",
          pillar: "MQ Level 0–1",
          domain: "Climate",
        },
      ],
    }),
    buildEuTaxSchemaDraft: vi.fn().mockResolvedValue({
      schema_id: "sch_eutax_ccm_516_solar",
      name: "EU Taxonomy · CCM · Solar PV",
      description: "Draft schema",
      version: 1,
      release_flag: "draft",
      activity_id: 516,
      objective: "CCM",
      sector: "Energy",
      nace_codes: ["D35.11"],
      fields: [
        {
          field_id: "eutax_ccm_516_aligned",
          name: "Taxonomy-Aligned Verdict (Deterministic Gate)",
          description: "Deterministic gate",
          data_type: "boolean",
          extraction_instructions: "Deterministic",
          seed_keywords: [],
          esrs_refs: ["EU-TAX-Art3"],
          derived_rule: { all_of: ["eutax_ccm_516_eligible", "eutax_ccm_516_sc_tsc"] },
          status: "draft",
        },
      ],
    }),
    installEuTaxSchema: vi.fn().mockResolvedValue({
      schema_id: "sch_eutax_ccm_516_solar",
      status: "installed",
    }),
  },
}));

function renderScreen() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <PanelHost><ReferenceLibrary /></PanelHost>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Design Studio ReferenceLibrary", () => {
  afterEach(cleanup);

  it("puts the inspector in the right pane's Inspector tab, not in the page, and the head names the screen, not Design Studio (AC-34, AC-35)", async () => {
    renderScreen();
    const tab = await screen.findByRole("tabpanel", { name: "Inspector" });
    expect(await within(tab).findByLabelText("Activity Inspector")).toBeTruthy();
    expect(document.querySelector("main .rl-inspector, .rl-split .rl-inspector")).toBeNull();
    expect(document.querySelector(".page-bar")!.textContent).toMatch(/^Reference Library & Crosswalk/);
    fireEvent.click(screen.getByRole("tab", { name: /Indicator Bank/i }));
    expect(await within(await screen.findByRole("tabpanel", { name: "Inspector" })).findByLabelText("Indicator Methodology Inspector")).toBeTruthy();
    // a row's name is a button, so the keyboard can pick the row
    expect(within(screen.getByRole("table")).getAllByRole("button").length).toBeGreaterThan(0);
  });

  it("renders EU Taxonomy activities, drafts & installs schema, switches all tabs, and opens/closes Standard Guide modal", async () => {
    renderScreen();

    await waitFor(() => {
      expect(screen.getAllByText(/Electricity generation using solar photovoltaic/i).length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: /Generate Schema Draft/i }));
    await waitFor(() => {
      expect(referenceLibraryApi.buildEuTaxSchemaDraft).toHaveBeenCalledWith(516);
      expect(screen.getByText(/sch_eutax_ccm_516_solar/i)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Copy JSON/i }));
    fireEvent.click(screen.getByRole("button", { name: /Install in Schema Workbench/i }));
    await waitFor(() => {
      expect(referenceLibraryApi.installEuTaxSchema).toHaveBeenCalledWith(516);
      expect(screen.getByRole("status").textContent).toMatch(/sch_eutax_ccm_516_solar/i);
    });

    fireEvent.click(screen.getByRole("tab", { name: /Indicator Bank/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/TPI MQ-1/i).length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getByRole("button", { name: /TPI Guide/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /Standard Overview Guide/i })).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: /Close/i }));

    fireEvent.click(screen.getByRole("tab", { name: /Standards Catalog/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Transition Pathway Initiative/i).length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("tab", { name: /Crosswalk Matrix/i }));
    await waitFor(() => {
      expect(screen.getByText(/TCFD Strat-a/i)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Standard Guides/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /Standard Overview Guide/i })).toBeTruthy();
      expect(screen.getByText(/Regulation \(EU\) 2020\/852/i)).toBeTruthy();
    });
  });
});
