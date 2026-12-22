import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { PanelHideContext } from "../src/lib/contextPanel";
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
        TPI: {
          title: "TPI Overview",
          anchor: "MQ v6.0",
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
    installEuTaxSchema: vi.fn().mockResolvedValue({
      schema_id: "sch_eutax_ccm_516_solar",
      status: "installed",
    }),
  },
}));

function renderScreen(at = "/transition/reference") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[at]}>
        <PanelHost><ReferenceLibrary /></PanelHost>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const inspector = async () => within(await screen.findByRole("tabpanel", { name: "Inspector" }));

describe("Design Studio ReferenceLibrary", () => {
  afterEach(cleanup);

  it("opens on the Standards Catalog, then Indicator Bank, Taxonomy Activities and Crosswalk", async () => {
    renderScreen();
    expect(screen.getAllByRole("tab").filter((t) => t.closest(".rl-tabs")).map((t) => t.textContent)).toEqual(["Standards Catalog", "Indicator Bank", "Taxonomy Activities", "Crosswalk"]);
    expect(await screen.findByRole("table", { name: "Standards" })).toBeTruthy();
    expect(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getAllByText("Design Studio")).toHaveLength(1);
  });

  it("explains the picked standard in the side panel, with no extra page, and links to its indicators", async () => {
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: "TPI" }));
    const panel = await inspector();
    expect(await panel.findByLabelText("Standard Inspector")).toBeTruthy();
    expect(panel.getByText("Science-based classification system.")).toBeTruthy();
    expect(panel.getByText("Meets TSC + DNSH + Art. 18 Minimum Safeguards.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector("main .rl-inspector")).toBeNull();

    fireEvent.click(panel.getByRole("button", { name: "Show indicators" }));
    expect(((await screen.findByRole("combobox", { name: "Standard" })) as HTMLSelectElement).value).toBe("TPI");
    await waitFor(() => expect(referenceLibraryApi.getLibrary).toHaveBeenCalledWith({ framework: "TPI", q: undefined }));
  });

  it("closes a pane that covers the page and drops an old search when it shows a standard's indicators", async () => {
    const hide = vi.fn(); // jsdom has no matchMedia: the pane counts as lying over the page
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/transition/reference?tab=indicators"]}>
          <PanelHideContext.Provider value={hide}><PanelHost><ReferenceLibrary /></PanelHost></PanelHideContext.Provider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByRole("searchbox", { name: "Search indicators" }), { target: { value: "biodiversity" } });
    fireEvent.click(screen.getByRole("tab", { name: "Standards Catalog" }));
    fireEvent.click(await screen.findByRole("button", { name: "TPI" }));
    fireEvent.click(await (await inspector()).findByRole("button", { name: "Show indicators" }));
    expect((screen.getByRole("searchbox", { name: "Search indicators" }) as HTMLInputElement).value).toBe("");
    expect(hide).toHaveBeenCalledTimes(1);
  });

  it("shows an indicator from the bank and from the crosswalk in the side panel", async () => {
    renderScreen("/transition/reference?tab=indicators");
    fireEvent.click(await screen.findByRole("button", { name: /Acknowledges Climate Change as/ }));
    expect(await (await inspector()).findByText("Does the company acknowledge climate change?")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Crosswalk" }));
    fireEvent.click(await screen.findByRole("button", { name: "Acknowledges Climate Change" }));
    expect(await (await inspector()).findByLabelText("Indicator Methodology Inspector")).toBeTruthy();
  });

  it("turns an activity into a schema with one button, then links to that schema", async () => {
    renderScreen("/transition/reference?tab=activities");
    fireEvent.click(await screen.findByRole("button", { name: /solar photovoltaic/ }));
    const panel = await inspector();
    expect(panel.getAllByRole("button").map((b) => b.textContent)).toContain("Create schema");
    fireEvent.click(panel.getByRole("button", { name: "Create schema" }));
    const link = await panel.findByRole("link", { name: "Open the schema" });
    expect(referenceLibraryApi.installEuTaxSchema).toHaveBeenCalledWith(516);
    expect(link.getAttribute("href")).toBe("#/definitions/extraction/sch_eutax_ccm_516_solar");
    expect(panel.queryByRole("button", { name: /schema/i })).toBeNull();
  });
});
