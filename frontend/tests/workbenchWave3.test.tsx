// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { FlowStepList } from "../src/components/workbench/FlowStepList";
import { ListPane } from "../src/components/workbench/ListPane";
import { PortfolioListPane } from "../src/components/workbench/PortfolioListPane";
import { RunsList } from "../src/components/workbench/RunsList";
import { StewardIQList } from "../src/components/workbench/StewardIQList";
import { ThemeLabList } from "../src/components/workbench/ThemeLabList";
import { cloneStudyIntoFlow, savedStudyLabel } from "../src/lib/argusStudyDraft";
import { computeStatusDots, screenMeta, WORKSPACE_DONE_WHEN } from "../src/lib/workbenchGuidance";
import { ArgusDocuments } from "../src/pages/ArgusDocuments";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { HomePage } from "../src/pages/Home";
import type { ArgusDraft, ArgusFlow as Flow } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function makeFlow(overrides: Partial<Flow> = {}): Flow {
  return {
    flow_id: "flow-1",
    step: 1,
    companies: [
      { company_id: "c1", name: "Acme Corp", ticker: "ACME", isin: null, lei: null, cik: null, entity_id: "e1", sector: "Energy", country: "DE" },
      { company_id: "c2", name: "Beta AG", ticker: "BETA", isin: null, lei: null, cik: null, entity_id: "e2", sector: "Utilities", country: "DE" },
    ],
    rows: [
      { company_id: "c1", name: "Acme Corp", ticker: "ACME", isin: null, lei: null, cik: null, entity_id: "e1", central_id: "1", sector: "Energy", country: "DE", problem: null, extracted_before: null, documents: 2, document_types: ["10-K"], identifiers: {}, master_identifiers: {} },
      { company_id: "c2", name: "Beta AG", ticker: "BETA", isin: null, lei: null, cik: null, entity_id: "e2", central_id: "2", sector: "Utilities", country: "DE", problem: null, extracted_before: null, documents: 0, document_types: [], identifiers: {}, master_identifiers: {} },
    ],
    reporting_year: 2025,
    source: "upload",
    files: [
      {
        key: "up:c1:10k.pdf",
        company_id: "c1",
        company_name: "Acme Corp",
        filename: "10k.pdf",
        doc_type: "10-K",
        year: 2025,
        source: "upload",
        passes: true,
        check: "OK",
        state: "kept",
        content_key: "ck1",
        duplicate_of: null,
        raw_url: null,
        page_url: null,
        pages: 120,
        reading: "parsed",
      },
    ],
    schema_choice: null,
    settings: { profile: "Standard", mode: "normal", overrides: {} },
    repeat: {},
    repeat_rows: [],
    identity_run_id: null,
    identity: null,
    discovery: null,
    run_id: null,
    benchmark: null,
    created_at: "2026-12-19T00:00:00Z",
    updated_at: "2026-12-19T00:00:00Z",
    ...overrides,
  } as Flow;
}

describe("Wave 3 Left Panel proc-step & done-when guidance", () => {
  it("renders proc-step status dots, mono subtitles, and pinned Done-when footer in ListPane", () => {
    render(<ListPane workspace="argus" hash="#/argus/glasbox" onPick={() => {}} />);
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(pane.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.argus);
    expect(pane.querySelector(".wb-proc-step[data-active='true'] .wb-proc-dot[data-state='active']")).not.toBeNull();
    expect(pane.textContent).toContain("flow · matrix · stream");
    expect(screenMeta("#/unknown")).toBeNull();
  });

  it("renders Done-when footer in ThemeLabList, PortfolioListPane, FlowStepList, and RunsList", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({}), { status: 200 }));

    const t = wrap(<ThemeLabList hash="#/rdLab" search="" onPick={() => {}} />);
    expect(t.container.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.rdLab);
    cleanup();

    const p = wrap(<PortfolioListPane hash="#/portfolios" search="" onPick={() => {}} />);
    expect(p.container.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.portfolios);
    cleanup();

    const f = wrap(<FlowStepList hash="#/argus/new" onPick={() => {}} />);
    expect(f.container.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.argus);
    cleanup();

    const r = wrap(<RunsList selected={null} onPick={() => {}} />);
    expect(r.container.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.argus);
  });
});

describe("Wave 3 Saved Study to Editable Draft loader", () => {
  it("formats readable study labels and clones only non-duplicate companies plus study settings", async () => {
    const draft = {
      flow_id: "study-prev",
      companies: [{ company_id: "c1", name: "Acme Corp" }, { company_id: "c3", name: "Gamma SE" }],
      schema_choice: { kind: "schema", schema_id: "transition_plan", version: 2, profile: null },
      settings: { profile: "Max", mode: "max", overrides: {} },
      run_id: "run-99",
    } as unknown as ArgusDraft;
    expect(savedStudyLabel(draft)).toContain("Acme Corp");
    expect(savedStudyLabel(draft)).toContain("transition_plan");
    expect(savedStudyLabel(draft)).toContain("run run-99");

    const sourceFlow = makeFlow({
      flow_id: "study-prev",
      companies: [
        { company_id: "c1", name: "Acme Corp", ticker: "ACME", isin: null, lei: null, cik: null, entity_id: "e1", sector: null, country: null },
        { company_id: "c3", name: "Gamma SE", ticker: "GAM", isin: "DE0001", lei: null, cik: null, entity_id: "e3", sector: null, country: null },
      ],
      reporting_year: 2024,
      source: "filings_web",
      schema_choice: { kind: "schema", schema_id: "transition_plan", version: 2, profile: null, pinned: false },
      settings: { profile: "Max", mode: "max", overrides: {} },
    });
    const patchedFlow = makeFlow({ reporting_year: 2024, source: "filings_web" });

    const client = {
      getArgusFlow: vi.fn().mockResolvedValue(sourceFlow),
      addFlowCompanies: vi.fn().mockResolvedValue(patchedFlow),
      patchArgusFlow: vi.fn().mockResolvedValue(patchedFlow),
    };

    const res = await cloneStudyIntoFlow("flow-1", [sourceFlow.companies[0]], "study-prev", client);
    expect(res.addedCompanies).toBe(1);
    expect(client.addFlowCompanies).toHaveBeenCalledTimes(1);
    expect(client.addFlowCompanies).toHaveBeenCalledWith("flow-1", {
      company: { name: "Gamma SE", ticker: "GAM", isin: "DE0001" },
    });
    expect(client.patchArgusFlow).toHaveBeenCalledWith("flow-1", expect.objectContaining({
      reporting_year: 2024,
      source: "filings_web",
      schema_choice: sourceFlow.schema_choice,
      settings: sourceFlow.settings,
    }));
  });

  it("renders Load saved study as draft in ArgusFlow Step 1 and loads chosen study", async () => {
    const current = makeFlow({ flow_id: "flow-1" });
    const prior = makeFlow({
      flow_id: "flow-prior",
      companies: [{ company_id: "c3", name: "Gamma SE", ticker: "GAM", isin: null, lei: null, cik: null, entity_id: "e3", sector: null, country: null }],
      reporting_year: 2024,
      run_id: "run-42",
    });

    vi.spyOn(api, "getArgusFlow").mockImplementation(async (id) => (id === "flow-prior" ? prior : current));
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [current as unknown as ArgusDraft, prior as unknown as ArgusDraft] });
    vi.spyOn(api, "addFlowCompanies").mockResolvedValue(makeFlow({ companies: [...current.companies, ...prior.companies] }));
    vi.spyOn(api, "patchArgusFlow").mockResolvedValue(makeFlow({ companies: [...current.companies, ...prior.companies], reporting_year: 2024 }));
    vi.spyOn(api, "flowAssist").mockResolvedValue({ summary: "", actions: [] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ options: [] }), { status: 200 }));

    wrap(<ArgusFlow flowId="flow-1" param="1" />);
    const select = await screen.findByLabelText(/Load saved study as draft/i);
    fireEvent.change(select, { target: { value: "flow-prior" } });
    fireEvent.click(screen.getByRole("button", { name: "Load draft" }));

    await waitFor(() => {
      expect(screen.getByText(/Loaded study settings and 1 company into this draft/i)).toBeTruthy();
    });
  });
});

describe("Wave 3 ArgusDocuments coverage matrix & per-company PDF dropzone", () => {
  it("shows coverage counts per company and uploads a PDF dropped onto a company row", () => {
    const flow = makeFlow();
    const uploadSpy = vi.spyOn(api, "uploadFlowDocument").mockResolvedValue(flow);
    const act = vi.fn((fn: () => Promise<Flow | void>) => {
      void fn();
    });

    render(<ArgusDocuments flow={flow} busy={false} act={act} refresh={() => {}} />);

    const table = screen.getByRole("table", { name: "Document coverage by company" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain("Acme Corp");
    expect(rows[1].textContent).toContain("Beta AG");
    expect(rows[1].textContent).toContain("Missing");

    // Drag over highlights the row, drop uploads the PDF for Beta AG
    fireEvent.dragOver(rows[1]);
    expect(rows[1].getAttribute("data-drop-active")).toBe("true");
    const pdf = new File(["%PDF-1.4"], "beta-2025.pdf", { type: "application/pdf" });
    fireEvent.drop(rows[1], { dataTransfer: { files: [pdf] } });

    expect(rows[1].getAttribute("data-drop-active")).toBeNull();
    expect(uploadSpy).toHaveBeenCalledWith("flow-1", "c2", "10-K", pdf);
  });
});

describe("Workbench parity polish (live dots, unified Argus Left Panel, StewardIQList, Home scroll)", () => {
  it("derives live semantic status dots from runs and inboxCount and renders them in ListPane", () => {
    const runningDots = computeStatusDots([{ run_type: "extraction", status: "running" }], 3);
    expect(runningDots["#/argus/glasbox"]).toBe("run");
    expect(runningDots["#/argus/review"]).toBe("warn");
    expect(runningDots["#/stewardship/review"]).toBe("warn");

    const failedDots = computeStatusDots([{ run_type: "extraction", status: "failed" }], 0);
    expect(failedDots["#/argus/glasbox"]).toBe("fail");
    expect(failedDots["#/argus/runs"]).toBe("fail");
    expect(failedDots["#/argus/review"]).toBeUndefined();

    const doneDots = computeStatusDots([{ run_type: "extraction", status: "completed" }], 0);
    expect(doneDots["#/argus/glasbox"]).toBe("done");

    render(<ListPane workspace="argus" hash="#/argus/docs" onPick={() => {}} statusDots={runningDots} />);
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(pane.querySelector(".wb-proc-dot[data-state='run']")).not.toBeNull();
    expect(pane.querySelector(".wb-proc-dot[data-state='warn']")).not.toBeNull();
  });

  it("keeps all 8 Argus screens visible in RunsList and FlowStepList and aligns StewardIQList Done-when footer", () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }));

    const r = wrap(<RunsList selected={null} onPick={() => {}} />);
    expect(r.container.textContent).toContain("Glasbox");
    expect(r.container.textContent).toContain("Docs page");
    expect(r.container.textContent).toContain("Recent runs");
    cleanup();

    const f = wrap(<FlowStepList hash="#/argus/new" onPick={() => {}} />);
    expect(f.container.textContent).toContain("Glasbox");
    expect(f.container.textContent).toContain("Inspector");
    expect(f.container.querySelectorAll("ol.dot-stepper > li")).toHaveLength(6);
    cleanup();

    const s = wrap(<StewardIQList hash="#/proxybeacon" search="" onPick={() => {}} statusDots={{ "#/stewardship/review": "warn" }} />);
    expect(s.container.querySelector(".wb-done-when")?.textContent).toContain(WORKSPACE_DONE_WHEN.stewardiq);
    expect(s.container.querySelector(".wb-proc-step")).not.toBeNull();
  });

  it("wraps Home Running now table in .home-scroll", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({
      runs: [{ run_id: "r1", run_type: "extraction", status: "running", company_count: 4, completed_count: 1, failed_count: 0, created_at: "2026-12-19T00:00:00Z" }],
    } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({}), { status: 200 }));

    const h = wrap(<HomePage />);
    await waitFor(() => {
      expect(h.container.querySelector(".home-scroll table.home-table")).not.toBeNull();
    });
  });
});
