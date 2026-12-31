// New extraction (spec app-layout-linear, slice 5: AC-54 to AC-60; reshaped by spec research-workbench, slice 5: the settings stand beside the schema on the Profile step, Start on the Check step, the steps are Companies and documents, Profile, Check).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { flowRulesApi } from "../src/lib/argusFlowRules";
import { savedApi } from "../src/lib/argusSaved";
import { renderWithQuery } from "./withQuery";
import { typedApi } from "../src/api/typedClient";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { PanelHost } from "./PanelHost";
import { companiesConfirmed, companyOfFile, docTypeOfFile, setupTarget } from "../src/lib/argusFlow";
import { pickIn } from "./pick";

const base = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25 };
const PROFILES = [{ name: "Standard", default: true, settings: base }];
const NO = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null };
const flow = (o: Record<string, unknown> = {}) => ({
  flow_id: "F", step: 1, companies: [{ company_id: "c1", name: "Acme" }, { company_id: "c2", name: "Beta" }], files: [], rows: [], repeat: {}, repeat_rows: [], schema_choice: null, run_id: null, starting: false,
  updated_at: "2026-12-06T10:00:00Z", settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: NO }, ...o,
});

/** The companies held in the portfolios, as step 1 lists them. */
const heldCompanies = (data: { id: string; name: string; sector: string | null; country: string | null }[]) =>
  vi.spyOn(typedApi, "GET").mockResolvedValue({ data, response: new Response() } as never);

/** Everything Start needs: a schema and a kept document. */
const READY = { step: 3, schema_choice: { kind: "schema", schema_id: "s1", version: 1 }, files: [{ company_id: "c1", state: "kept", content_key: "k" }] };

function stubSettings() {
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES as never);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: { max: { evidence_max_chunks: 20, extraction_group_size: 0, confidence_review_threshold: 0.8 } } } as never);
}
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("setupTarget", () => {
  const f = { flow_id: "F", run_id: "R" };
  it("AC-55: no step, Settings and Documents go to step 1; steps 1, 3 and check show themselves", () => {
    expect(setupTarget(undefined, f)).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("settings", f)).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("2", f)).toEqual({ to: "#/argus/F/1" });
    expect(["1", "3", "check"].map((p) => setupTarget(p, f))).toEqual([{ step: 1 }, { step: 3 }, { step: "check" }]);
  });
  it("AC-56 and AC-57: /4 goes to the run page, /5, /5/<item> and /review to Review; without a run back to Check", () => {
    expect(setupTarget("4", f)).toEqual({ to: "#/argus/run/R" });
    expect(setupTarget("5", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("review", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("5", f, "K")).toEqual({ to: "#/argus/review/R/K" });
    expect(setupTarget("4", { flow_id: "F", run_id: null })).toEqual({ to: "#/argus/F/check" });
    expect(setupTarget("zzz", { ...f, step: 2 })).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("7", { ...f, step: 5 })).toEqual({ to: "#/argus/F/3" });
  });
});

describe("companiesConfirmed", () => {
  it("follows the user's confirmation; an extraction from before it counts once it got past step 1", () => {
    expect(companiesConfirmed({ step: 1 })).toBe(false);
    expect(companiesConfirmed({ step: 3 })).toBe(true);
    expect(companiesConfirmed({ step: 3, companies_confirmed: false })).toBe(false);
    expect(companiesConfirmed({ step: 1, companies_confirmed: true })).toBe(true);
  });
});

describe("a dropped file's company and type", () => {
  const companies = [
    { name: "E.ON SE", ticker: "EOAN", isin: "DE000ENAG999" }, { name: "RWE AG", ticker: "RWE", isin: null },
    { name: "Siemens AG", ticker: "SIE", isin: null }, { name: "Siemens Energy AG", ticker: "ENR", isin: null },
  ];
  it("reads the company from its name, ticker or ISIN, the longest match first", () => {
    expect(companyOfFile("RWE_annual-report_2025.pdf", companies)?.name).toBe("RWE AG");
    expect(companyOfFile("DE000ENAG999.pdf", companies)?.name).toBe("E.ON SE");
    expect(companyOfFile("siemens-energy-2025.pdf", companies)?.name).toBe("Siemens Energy AG");
    expect(companyOfFile("Siemens 2025.pdf", companies)?.name).toBe("Siemens AG");
    expect(companyOfFile("prwerk.pdf", companies)).toBeNull(); // part of a word is no match
    expect(companyOfFile("RWE.pdf", [companies[1], { ...companies[1], name: "RWE SE" }])).toBeNull(); // two fit equally well
  });
  it("reads the type, and takes the annual report when the name says nothing", () => {
    expect(["x-10k.pdf", "x proxy 2025.pdf", "Transition_Plan.pdf", "ESG-Report.pdf", "Annual Report.pdf", "x.pdf"].map(docTypeOfFile))
      .toEqual(["10-K", "DEF-14A", "transition_plan", "sustainability_report", "annual_report", "10-K"]);
  });
});

describe("ArgusFlow source page", () => {
  const withRun = flow({ run_id: "R", step: 5 });
  it("AC-27b: /5/<item>/source shows the source page of the item, not Review", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(withRun as never);
    vi.spyOn(api, "getItemContext").mockReturnValue(new Promise(() => {}) as never);
    vi.spyOn(api, "getItemPassages").mockReturnValue(new Promise(() => {}) as never);
    window.location.hash = "#/argus/F/5/K/source";
    render(<ArgusFlow flowId="F" param="5" itemKey="K" view="source" />);
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(window.location.hash).toBe("#/argus/F/5/K/source");
  });
  it("AC-27b: any other step-5 hash still goes to Review", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(withRun as never);
    window.location.hash = "#/argus/F/5/K/detail";
    render(<ArgusFlow flowId="F" param="5" itemKey="K" view="detail" />);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/review/R/K"));
  });
});

describe("New extraction setup", () => {
  const mount = (param: string) => renderWithQuery(<PanelHost><ArgusFlow flowId="F" param={param} /></PanelHost>);

  it("AC-54: step 1 names the companies and has the Documents under them", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    mount("1");
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Companies");
    expect(document.querySelector(".page-what")!.textContent).toBe("Acme, Beta"); // whose extraction it is, under the head
    expect(screen.getByRole("heading", { name: "Documents", level: 2 })).toBeTruthy();
    expect(screen.getByRole("table", { name: "Companies" })).toBeTruthy();
  });

  it("AC-59: Mode max in the settings beside the schema is saved as settings.overrides.mode", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow() as never);
    mount("3");
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    const settings = await screen.findByRole("group", { name: "Settings" });
    expect(screen.getByRole("group", { name: "Schema" })).toBeTruthy(); // schema and settings on one page
    const mode = (await within(settings).findByLabelText("Mode")) as HTMLSelectElement;
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(mode, { target: { value: "max" } });
    await waitFor(() => expect(patch).toHaveBeenCalled());
    expect(patch).toHaveBeenCalledWith("F", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20 }) }) });
  });

  it("AC-60: Start on the Check page posts one start and opens the run's page", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/glasbox/R9"));
  });

  it("Start still works when the run list holds records with the fewest fields", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [{ run_id: "rN", run_type: "extraction", status: "running" }] } as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "rN" }) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/glasbox/rN"));
  });

  it("Start waits until the flow has a chosen profile, and says what is missing", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("check");
    const button = await screen.findByRole("button", { name: "Start" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/choose what to extract, keep a document/)).toBeTruthy();
    fireEvent.click(button);
    expect(start).not.toHaveBeenCalled();
  });

  it("Start waits for a kept document too: the same rule as the warning beside it", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, files: [] }) as never);
    mount("check");
    expect(((await screen.findByRole("button", { name: "Start" })) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Something is still missing/)).toBeTruthy();
  });

  it("Check does not start with an older version of the schema, and names the newest", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    vi.spyOn(api, "listSchemas").mockResolvedValue([{ schema_id: "s1", version: 1, name: "Capex" }, { schema_id: "s1", version: 2, name: "Capex" }] as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", version: 1, name: "Capex", release_flag: true, fields: [] } as never);
    mount("check");
    expect(await screen.findByText(/pick version 2, the newest, of Capex on Extraction Profile/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Start" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("Continue to check saves the rules typed on the page first, and stays when they are refused", async () => {
    stubSettings();
    vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
    const f = flow({ ...READY, companies_confirmed: true });
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(f as never);
    vi.spyOn(api, "listSchemas").mockResolvedValue([{ schema_id: "s1", version: 1, name: "Capex", field_count: 1 }] as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", version: 1, name: "Capex", release_flag: true, fields: [{ field_id: "a", name: "Total", description: "", data_type: "number", extraction_instructions: "", source_doc_types: [], seed_keywords: [] }] } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f as never);
    const save = vi.spyOn(flowRulesApi, "save").mockRejectedValueOnce(new Error("400: a: Input should be greater than 0")).mockResolvedValue({ ...f, field_rules: { a: { check_config: { max_value: 80 } } } } as never);
    window.location.hash = "#/argus/F/3";
    mount("3");
    fireEvent.change(await screen.findByLabelText("Maximum for Total"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue to check" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Input should be greater than 0");
    expect(patch).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#/argus/F/3");
    fireEvent.click(screen.getByRole("button", { name: "Continue to check" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F/check"));
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("Check does not start while the companies were opened again and not confirmed", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, step: 3, companies_confirmed: false }) as never);
    mount("check");
    expect(((await screen.findByRole("button", { name: "Start" })) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("group", { name: "Start the run" }).textContent).toContain("confirm the companies");
  });

  it("Check shows every company with its documents, the schema and the settings, and says who is left out", async () => {
    stubSettings();
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", version: 1, name: "Capex", release_flag: true, fields: [{}, {}] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    mount("check");
    const table = within(await screen.findByRole("region", { name: "Companies in this run" }));
    expect(table.getAllByRole("row").slice(1).map((r) => [...r.children].slice(0, 3).map((c) => c.textContent))).toEqual([["Acme", "", "On file"], ["Beta", "", "None"]]);
    expect((await screen.findAllByText("Capex v1")).length).toBeGreaterThan(0); // in the card and in All settings
    fireEvent.click(screen.getByText("All settings"));
    expect((await screen.findByText("Quality")).nextElementSibling?.textContent).toBeTruthy(); // the settings of the profile, one per line
    expect(screen.getByText("Settings template").nextElementSibling?.textContent).toBe("Standard");
    expect(screen.getByRole("group", { name: "Start the run" }).textContent).toContain("1 company, 1 document · 1 company has no document and is left out");
    expect(screen.getByText("2 companies · 1 without a report yet")).toBeTruthy();
  });

  it("Check keeps Skip and Run again in the row's menu with the link to the earlier extraction, and Remove beside it", async () => {
    stubSettings();
    const before = { kind: "same", company_id: "c1", run_id: "rOld", approved: 3, waiting: 1, extracted_at: "2026-12-01T10:00:00Z" };
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, repeat_rows: [before] }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ ...READY, repeat_rows: [before], repeat: { c1: "skip" } }) as never);
    const remove = vi.spyOn(api, "removeFlowCompany").mockResolvedValue(flow(READY) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Actions for Acme" }));
    expect((await screen.findByRole("menuitem", { name: /^Extracted/ })).getAttribute("href")).toBe("#/review/extraction/rOld");
    fireEvent.click(screen.getByRole("menuitem", { name: "Skip" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { repeat: { c1: "skip" } }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Beta" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("F", "c2"));
  });

  it("Check lists 200 companies first, more when the list is scrolled to its end, and the search covers all", async () => {
    stubSettings();
    const companies = Array.from({ length: 450 }, (_, i) => ({ company_id: `c${i}`, name: i === 449 ? "SAP SE" : `Firm ${i}`, sector: "Industrials" }));
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, companies }) as never);
    mount("check");
    const box = await screen.findByRole("region", { name: "Companies in this run" });
    expect(box.querySelectorAll("tbody tr")).toHaveLength(200);
    Object.defineProperty(box, "scrollHeight", { configurable: true, value: 1000 });
    Object.defineProperty(box, "clientHeight", { configurable: true, value: 480 });
    fireEvent.scroll(box, { target: { scrollTop: 520 } });
    await waitFor(() => expect(box.querySelectorAll("tbody tr")).toHaveLength(400));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search company or sector" }), { target: { value: "sap" } });
    expect(box.querySelectorAll("tbody tr")).toHaveLength(1); // SAP was not among the first 200
    expect(screen.getByRole("button", { name: "No report yet" })).toBeTruthy();
  });

  it("Check saves the cost limit typed into its card as an override of the settings template", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow(READY) as never);
    mount("check");
    const field = await screen.findByRole("spinbutton");
    await waitFor(() => expect((field as HTMLInputElement).value).toBe("25"));
    fireEvent.change(field, { target: { value: "30" } });
    fireEvent.blur(field);
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { settings: expect.objectContaining({ overrides: expect.objectContaining({ cost_limit_usd: 30 }) }) }));
  });

  it("Check: a limit typed and Start pressed once start the run with that limit; the limit is stored first and Start never locks for it", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const order: string[] = [];
    let stored: (f: unknown) => void = () => undefined;
    vi.spyOn(api, "patchArgusFlow").mockImplementation((() => { order.push("limit"); return new Promise((resolve) => { stored = resolve; }); }) as never);
    vi.spyOn(api, "startArgusFlow").mockImplementation((async () => { order.push("start"); return flow({ run_id: "R9" }); }) as never);
    mount("check");
    const field = await screen.findByRole("spinbutton");
    await waitFor(() => expect((field as HTMLInputElement).value).toBe("25"));
    fireEvent.change(field, { target: { value: "30" } });
    fireEvent.blur(field); // the press on Start takes the focus from the field first
    const start = screen.getByRole("button", { name: "Start" }) as HTMLButtonElement;
    expect(start.disabled).toBe(false);
    expect((field as HTMLInputElement).value).toBe("30");
    fireEvent.click(start);
    expect(order).toEqual(["limit"]); // the start waits for the limit
    stored(flow({ ...READY, settings: { mode: "normal", batch: false, profile: "Standard", overrides: { ...NO, cost_limit_usd: 30 } } }));
    await waitFor(() => expect(order).toEqual(["limit", "start"]));
  });

  it("Check says why an amount is not allowed, and keeps it in the field", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const patch = vi.spyOn(api, "patchArgusFlow");
    mount("check");
    const field = (await screen.findByRole("spinbutton")) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("25"));
    fireEvent.change(field, { target: { value: "-5" } });
    fireEvent.blur(field);
    expect((await screen.findByRole("alert")).textContent).toBe("The limit must be at least 0.01");
    expect(field.value).toBe("-5");
    expect(patch).not.toHaveBeenCalled();
  });

  it("Check does not start with another limit than the one typed: not when it is not allowed, not when it could not be stored", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockRejectedValue(new Error("500: broken"));
    mount("check");
    const field = (await screen.findByRole("spinbutton")) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe("25"));
    fireEvent.change(field, { target: { value: "0" } });
    fireEvent.blur(field);
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect((await screen.findAllByText("The limit must be at least 0.01")).length).toBeGreaterThan(0);
    await waitFor(() => expect(document.activeElement).toBe(field)); // Start stopped here: this is where to go on
    fireEvent.change(field, { target: { value: "5" } });
    fireEvent.blur(field);
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findAllByText("The limit could not be saved. Try again.")).toHaveLength(1); // said once, beside the field
    expect(screen.queryByText(/broken/)).toBeNull();
    expect(patch).toHaveBeenCalled();
    expect(start).not.toHaveBeenCalled();
    expect(field.value).toBe("5");
  });

  it("Check: removing a company from a confirmed list leaves the list confirmed", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, companies_confirmed: true }) as never);
    vi.spyOn(api, "removeFlowCompany").mockResolvedValue(flow({ ...READY, companies_confirmed: false, companies: [{ company_id: "c1", name: "Acme" }] }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ ...READY, companies_confirmed: true, companies: [{ company_id: "c1", name: "Acme" }] }) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Beta" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { companies_confirmed: true }));
    expect((await screen.findByRole("group", { name: "Start the run" })).textContent).toContain("Ready to start");
  });

  it("Start is locked and working until the run is there, and ready again when it failed", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    let fail: (e: Error) => void = () => undefined;
    vi.spyOn(api, "startArgusFlow").mockReturnValue(new Promise((_, reject) => { fail = reject; }));
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    expect((await screen.findByRole("button", { name: "Start", busy: true }) as HTMLButtonElement).disabled).toBe(true);
    fail(new Error("no"));
    expect((await screen.findByRole("button", { name: "Start", busy: false }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("Check has every settings row before the settings are there, so the Start bar does not move", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    let arrive: (v: never) => void = () => undefined;
    vi.spyOn(api, "listArgusProfiles").mockReturnValue(new Promise((resolve) => { arrive = resolve; }));
    mount("check");
    const cost = await screen.findByText("Cost limit (USD)");
    expect(cost.nextSibling?.textContent).toBe("—");
    const rows = document.querySelectorAll(".flow-check-settings > div").length;
    arrive(PROFILES as never);
    await waitFor(() => expect(cost.nextSibling?.textContent).toBe("25"));
    expect(document.querySelectorAll(".flow-check-settings > div")).toHaveLength(rows);
  });

  it("Save study and Save profile stand beside Start and ask for a name in the bar", async () => {
    stubSettings();
    vi.spyOn(typedApi, "GET").mockImplementation((async (path: string) => ({ data: path.endsWith("extraction-profiles") ? [{ name: "Strict" }] : {}, response: new Response() })) as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const study = vi.spyOn(savedApi, "saveStudy").mockResolvedValue(flow({ ...READY, name: "Utilities" }) as never);
    const profile = vi.spyOn(savedApi, "saveProfile").mockRejectedValueOnce(new Error("503: Database is down")).mockResolvedValue({} as never);
    mount("check");
    const bar = within(await screen.findByRole("group", { name: "Start the run" }));
    expect(bar.getAllByRole("button").map((b) => b.textContent)).toEqual(["Save study", "Save profile", "Start"]);

    fireEvent.click(bar.getByRole("button", { name: "Save study" }));
    fireEvent.change(bar.getByLabelText("Name of the study"), { target: { value: " Utilities " } });
    fireEvent.click(bar.getByRole("button", { name: "Save" }));
    await bar.findByText('Study "Utilities" saved. Load it under Companies.');
    expect(study).toHaveBeenCalledWith("F", "Utilities");

    fireEvent.click(bar.getByRole("button", { name: "Save profile" }));
    const name = bar.getByLabelText("Name of the profile");
    fireEvent.change(name, { target: { value: "Strict" } }); // a taken name asks to replace it
    expect(bar.getByText("A profile has this name.")).toBeTruthy();
    fireEvent.click(bar.getByRole("button", { name: "Replace" }));
    await bar.findByText(/Database is down/); // the form stays open with the reason
    fireEvent.click(bar.getByRole("button", { name: "Replace" }));
    await bar.findByText('Profile "Strict" saved. Choose it under Extraction Profile.');
    expect(profile).toHaveBeenLastCalledWith("F", "Strict", true);

    fireEvent.click(bar.getByRole("button", { name: "Save profile" }));
    fireEvent.keyDown(bar.getByLabelText("Name of the profile"), { key: "Escape" });
    expect(bar.getByText("Ready to start")).toBeTruthy();
  });

  it("Check of a study that has started offers its progress, not a second start", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ ...READY, run_id: "R1" }) as never);
    mount("check");
    const bar = within(await screen.findByRole("group", { name: "Start the run" }));
    expect(bar.getByText("This extraction has started")).toBeTruthy();
    expect(bar.queryByRole("button", { name: "Start" })).toBeNull();
    expect(bar.getByRole("link", { name: "Open progress" }).getAttribute("href")).toBe("#/argus/glasbox/R1");
  });

  it("no step opens the right panel by itself", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const show = vi.fn();
    renderWithQuery(<PanelHost show={show}><ArgusFlow flowId="F" param="1" /></PanelHost>);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("tabpanel", { name: "Setup" })).toBeNull();
    expect(show).not.toHaveBeenCalled();
  });

  it("a failed start shows the error and allows another try", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockRejectedValue(new Error("No model key"));
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    expect((await screen.findAllByRole("alert")).map((a) => a.textContent).join(" ")).toContain("No model key");
    await waitFor(() => expect((screen.getByRole("button", { name: "Start" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(2));
  });

  it("5.3: Companies has its Continue in the head and its count beside the table; the head button moves to the profile", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ companies_confirmed: true, rows: [{ company_id: "c1", name: "Acme", problem: null, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null }], files: [{ key: "a", company_id: "c1", company_name: "Acme", filename: "a.pdf", doc_type: "10-K", year: 2025, source: "upload", state: "kept", passes: true, check: "ok", content_key: "a" }] }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ step: 3 }) as never);
    mount("1");
    const rail = await screen.findByRole("complementary", { name: "Companies of this study" });
    expect(within(rail).queryByRole("heading", { name: "Companies" })).toBeNull(); // the title bar says it
    await waitFor(() => expect((screen.getByRole("button", { name: "Continue to extraction profile" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Continue to extraction profile" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { step: 3 }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F/3"));
  });

  it("5.4: the Documents under the companies count their files in a strip, and Continue to extraction profile waits for a kept file", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const file = (key: string, state: string | null, passes: boolean) => ({ key, company_id: "c1", company_name: "Acme", filename: `${key}.pdf`, doc_type: "10-K", year: 2025, source: "upload", state, passes, check: "ok", content_key: key });
    const get = vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ step: 2, companies_confirmed: true, source: "upload", files: [file("a", null, false)] }) as never);
    mount("1");
    const strip = await screen.findByLabelText("Documents of this run");
    expect(strip.textContent).toMatch(/1 document.*0 kept.*1 needs a look.*1 company without a file.*No file kept yet/);
    expect((screen.getByRole("button", { name: "Continue to extraction profile" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    get.mockResolvedValue(flow({ step: 2, companies_confirmed: true, source: "upload", files: [file("a", "kept", true)] }) as never);
    mount("1");
    await waitFor(() => expect((screen.getByRole("button", { name: "Continue to extraction profile" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("5.3: the rows keep Edit and Remove, the rail keeps Ask ARP's fixes, Resolve identities and the ways to add companies", async () => {
    const row = (id: string, name: string, problem: string | null) => ({ company_id: id, name, problem, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null });
    const f = flow({ rows: [row("c1", "Acme", null), row("c2", "Beta", "No identifier")] });
    heldCompanies([{ id: "id-g", name: "Gamma", sector: null, country: null }]);
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 1, message: "Beta: no identifier.", actions: [{ kind: "edit_company", company_id: "c2", label: "Edit Beta" }] } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(f as never);
    const update = vi.spyOn(api, "updateFlowCompany").mockResolvedValue(f as never);
    const remove = vi.spyOn(api, "removeFlowCompany").mockResolvedValue(f as never);
    const identity = vi.spyOn(api, "startIdentityRun").mockResolvedValue({ run_id: "I1" } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockResolvedValue(f as never);
    const upload = vi.spyOn(api, "uploadFlowCompanies").mockResolvedValue(f as never);
    mount("1");
    const rail = await screen.findByRole("complementary", { name: "Companies of this study" });
    fireEvent.click(await within(rail).findByRole("button", { name: "Edit Beta" })); // Ask ARP's fix opens the row's form
    fireEvent.change(within(await screen.findByRole("form", { name: "Edit Beta" })).getByLabelText("ISIN"), { target: { value: "XS0000000001" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(update).toHaveBeenCalledWith("F", "c2", expect.objectContaining({ name: "Beta", isin: "XS0000000001" })));
    fireEvent.click(await screen.findByRole("button", { name: "Edit Acme" })); // a row's own Edit, then Cancel
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Acme" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("F", "c1"));
    fireEvent.click(within(rail).getByRole("button", { name: "Resolve identities" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { identity_run_id: "I1" }));
    expect(identity).toHaveBeenCalled();
    fireEvent.click(await within(rail).findByRole("checkbox", { name: /Gamma/ }));
    fireEvent.click(within(rail).getByRole("button", { name: "Add 1 company" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith("F", { company_ids: ["id-g"] }));
    fireEvent.click(within(rail).getByRole("button", { name: "Upload" }));
    fireEvent.change(within(rail).getByLabelText("Upload a list"), { target: { files: [new File(["name\nZed"], "z.csv")] } });
    await waitFor(() => expect(upload).toHaveBeenCalled());
  });

  it("the companies come from the portfolios: found by name, sector or country, those already in are closed, and all shown are ticked at once", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ companies: [{ company_id: "c1", name: "Acme", entity_id: "id-a" }] }) as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockRejectedValueOnce(new Error("down")).mockResolvedValue(flow() as never);
    heldCompanies([
      { id: "id-a", name: "Acme", sector: "Steel", country: "US" }, { id: "id-r", name: "RWE AG", sector: "Utilities", country: "DE" },
      { id: "id-e", name: "E.ON SE", sector: "Utilities", country: "DE" }, { id: "id-s", name: "SAP SE", sector: "Software", country: "DE" }]);
    mount("1");
    const box = within(await screen.findByRole("group", { name: "Single companies" }));
    const acme = (await box.findByRole("checkbox", { name: /Acme/ })) as HTMLInputElement;
    expect([acme.checked, acme.disabled]).toEqual([true, true]);
    expect((box.getByRole("button", { name: "Add companies" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box.getByRole("searchbox"), { target: { value: "de util" } });
    expect(box.getAllByRole("listitem").map((r) => r.textContent)).toEqual(["RWE AGUtilitiesDE", "E.ON SEUtilitiesDE"]);
    fireEvent.click(box.getByRole("checkbox", { name: "Select all 2" }));
    fireEvent.click(box.getByRole("button", { name: "Add 2 companies" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith("F", { company_ids: ["id-r", "id-e"] }));
    await waitFor(() => expect((box.getByRole("button", { name: "Add 2 companies" }) as HTMLButtonElement).disabled).toBe(false)); // it failed: the ticks stay
    fireEvent.click(box.getByRole("button", { name: "Add 2 companies" }));
    await box.findByRole("button", { name: "Add companies" });
    fireEvent.change(box.getByRole("searchbox"), { target: { value: "nobody" } });
    expect(box.getByText("No company matches.")).toBeTruthy();
    expect(box.getByText("0 shown of 4")).toBeTruthy();
  });

  it("a whole index, portfolio or saved universe is chosen in one list and added together", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [{ kind: "universe", id: "runs/_universes/eu.json", name: "EU utilities", version: null, as_of: null, status: "saved", by: null, count: 12, used_by: [] }] } as never);
    vi.spyOn(typedApi, "GET").mockImplementation((async (path: string) => ({
      data: path === "/api/argus/company-lists" ? [{ kind: "portfolio", id: "portfolio:p1", name: "Core Equity", companies: 1 }, { kind: "index", id: "portfolio:dax", name: "DAX", companies: 40 }] : [],
      response: new Response(),
    })) as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockResolvedValue(flow() as never);
    mount("1");
    fireEvent.click(await screen.findByRole("button", { name: "Portfolio or index" }));
    const select = await screen.findByLabelText("Index, portfolio or saved universe");
    await waitFor(() => expect(select.textContent).toBe("Choose one…"));
    fireEvent.click(select);
    const groups = within(await screen.findByRole("listbox")).getAllByRole("group").slice(1); // the first holds "Choose one…"
    expect(groups.map((g) => [g.querySelector("p")!.textContent, within(g).getAllByRole("option").map((o) => o.textContent)])).toEqual([
      ["Indices", ["DAX · 40 companies"]], ["Portfolios", ["Core Equity · 1 company"]], ["Saved universes", ["EU utilities · 12 companies"]]]);
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
    await pickIn(select, "DAX · 40 companies");
    fireEvent.click(screen.getByRole("button", { name: "Add 40 companies" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith("F", { list_id: "portfolio:dax" }));
    await waitFor(() => expect(select.textContent).toBe("Choose one…")); // added: ready for the next one
    await pickIn(select, "EU utilities · 12 companies");
    fireEvent.click(screen.getByRole("button", { name: "Add 12 companies" }));
    await waitFor(() => expect(add).toHaveBeenLastCalledWith("F", { universe_path: "runs/_universes/eu.json" }));
  });

  it("a list with no company has no button with a zero: Add companies stays off (ten-small-ux-findings AC-36)", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(typedApi, "GET").mockImplementation((async (path: string) => ({
      data: path === "/api/argus/company-lists" ? [{ kind: "portfolio", id: "portfolio:e", name: "Empty fund", companies: 0 }] : [],
      response: new Response(),
    })) as never);
    mount("1");
    fireEvent.click(await screen.findByRole("button", { name: "Portfolio or index" }));
    const select = await screen.findByLabelText("Index, portfolio or saved universe");
    await waitFor(() => expect(select.textContent).toBe("Choose one…"));
    await pickIn(select, "Empty fund · 0 companies");
    const add = screen.getByRole("button", { name: "Add companies" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Add 0/ })).toBeNull();
  });

  it("the companies are confirmed first: then the documents open and the list is closed; Change companies opens it again", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = [{ company_id: "c1", name: "Acme", problem: null, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null }];
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows, files: READY.files }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockImplementation(async (_id, body) => flow({ rows, files: READY.files.map((f) => ({ ...f, key: "a", company_name: "Acme", filename: "a.pdf", doc_type: "10-K", source: "upload", passes: true, check: "ok" })), ...body }) as never);
    mount("1");
    const bar = within(await screen.findByRole("group", { name: "Confirm the companies" }));
    expect(screen.queryByRole("table", { name: "Files" })).toBeNull();
    expect(screen.getByText("Confirm the companies first")).toBeTruthy(); // why Continue is closed
    expect((screen.getByRole("button", { name: "Continue to extraction profile" }) as HTMLButtonElement).disabled).toBe(true);
    // ten-small-ux-findings AC-32: Continue is the blue button, Confirm is outlined
    expect(bar.getByRole("button", { name: "Confirm 2 companies" }).classList.contains("secondary")).toBe(true);
    expect(screen.getByRole("button", { name: "Continue to extraction profile" }).classList.contains("secondary")).toBe(false);
    fireEvent.click(bar.getByRole("button", { name: "Confirm 2 companies" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { companies_confirmed: true }));
    expect(await screen.findByRole("table", { name: "Files" })).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Documents"));
    expect(bar.getByText("✓ 2 companies confirmed")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit Acme" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Add companies" })).toBeNull();
    expect((screen.getByRole("button", { name: "Continue to extraction profile" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(bar.getByRole("button", { name: "Change companies" }));
    await waitFor(() => expect(patch).toHaveBeenLastCalledWith("F", { companies_confirmed: false }));
    expect(await screen.findByRole("button", { name: "Edit Acme" })).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Files" })).toBeNull();
  });

  it("an identity run that left a company unmatched can be tried again", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = [{ company_id: "c2", name: "Beta", problem: "No identifier", identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null }];
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows, identity_run_id: "I1", identity: { status: "completed" } }) as never);
    mount("1");
    expect(await screen.findByText(/The identity run ended \(completed\): 1 company still has no identifier/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Resolve identities" })).toBeTruthy();
  });

  it("a started extraction offers no way to add companies or resolve identities", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = [{ company_id: "c2", name: "Beta", problem: "No identifier", identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null }];
    const get = vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows, run_id: "R" }) as never);
    mount("1");
    const band = await screen.findByRole("complementary", { name: "Companies of this study" });
    expect(within(band).queryByRole("region", { name: "Add companies" })).toBeNull();
    expect(within(band).queryByRole("button", { name: "Resolve identities" })).toBeNull();
    expect(screen.getByText("This extraction has started. Make a new one to change its companies.")).toBeTruthy();
    cleanup();
    get.mockResolvedValue(flow({ rows }) as never);
    mount("1");
    expect(await screen.findByRole("region", { name: "Add companies" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Resolve identities" })).toBeTruthy();
  });

  const row = (id: string, name: string) => ({ company_id: id, name, sector: "Steel", country: "US", problem: null, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null });

  it("Companies: one switch holds the ways to add companies, and Earlier extraction shows only when there is an earlier study", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    heldCompanies([]);
    mount("1");
    const ways = within(await screen.findByRole("group", { name: "Way to add companies" }));
    expect(ways.getAllByRole("button").map((b) => b.textContent)).toEqual(["Search", "Portfolio or index", "Upload"]);
    expect(ways.getByRole("button", { name: "Search" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(ways.getByRole("button", { name: "Upload" }));
    expect(screen.getByText("CSV or JSON with the company name. ISIN, LEI or ticker help to match it.")).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Single companies" })).toBeNull(); // one way at a time
    cleanup();
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [flow({ flow_id: "P", name: "Old study", run_id: "r1" })] } as never);
    mount("1");
    fireEvent.click(await screen.findByRole("button", { name: "Earlier extraction" }));
    expect(await screen.findByLabelText(/Load saved study as draft/)).toBeTruthy();
  });

  it("Companies: 'In this extraction' counts the companies and a removal shows at once; what else changes the list waits for the server", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const both = flow({ rows: [row("c1", "Acme"), row("c2", "Beta")] });
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(both as never);
    heldCompanies([]);
    let answer: (f: unknown) => void = () => undefined;
    const remove = vi.spyOn(api, "removeFlowCompany").mockImplementation((() => new Promise((resolve) => { answer = resolve; })) as never);
    mount("1");
    const box = within(await screen.findByRole("region", { name: "In this extraction" }));
    expect(box.getByText("2 companies")).toBeTruthy();
    fireEvent.click(box.getByRole("button", { name: "Remove Acme" }));
    expect(await box.findByText("1 company")).toBeTruthy(); // the server has not answered yet
    expect(box.queryByRole("button", { name: "Remove Acme" })).toBeNull();
    expect(remove).toHaveBeenCalledWith("F", "c1");
    expect((screen.getByRole("button", { name: "Confirm 1 company" }) as HTMLButtonElement).disabled).toBe(true);
    answer(flow({ companies: [{ company_id: "c2", name: "Beta" }], rows: [row("c2", "Beta")] }));
    await waitFor(() => expect((screen.getByRole("button", { name: "Confirm 1 company" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("Companies: a removal the server refused brings the company back and says why", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows: [row("c1", "Acme"), row("c2", "Beta")] }) as never);
    heldCompanies([]);
    vi.spyOn(api, "removeFlowCompany").mockRejectedValue(new Error("409: has started"));
    mount("1");
    const box = within(await screen.findByRole("region", { name: "In this extraction" }));
    fireEvent.click(box.getByRole("button", { name: "Remove Acme" }));
    expect((await screen.findByRole("alert")).textContent).toContain("has started");
    expect(await box.findByRole("button", { name: "Remove Acme" })).toBeTruthy();
    expect(box.getByText("2 companies")).toBeTruthy();
  });

  it("Companies: with 250 companies the page holds 200 rows of the list and of the table, more load at the end, and the search covers all", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = Array.from({ length: 250 }, (_, i) => row(`c${i}`, `Company ${i}`));
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ companies: rows.map((r) => ({ company_id: r.company_id, name: r.name })), rows }) as never);
    heldCompanies([]);
    mount("1");
    const box = within(await screen.findByRole("region", { name: "In this extraction" }));
    const list = box.getByRole("list", { name: "Companies in this extraction" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(200);
    expect(within(screen.getByRole("table", { name: "Companies" })).getAllByRole("row")).toHaveLength(201); // the head and 200
    fireEvent.scroll(list);
    expect(within(list).getAllByRole("listitem")).toHaveLength(250);
    fireEvent.change(box.getByRole("searchbox", { name: "Search the companies" }), { target: { value: "company 249" } });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Company 249No report yet"]);
    expect(box.getByText("1 of 250")).toBeTruthy();
  });

  it("Check: Start pressed while a removal is on its way does not start when the server refuses it, and the page says why", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(READY) as never);
    let refuse: (e: Error) => void = () => undefined;
    const remove = vi.spyOn(api, "removeFlowCompany").mockImplementation((() => new Promise((_, reject) => { refuse = reject; })) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Beta" }));
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(remove).toHaveBeenCalled());
    refuse(new Error("500: store down"));
    expect((await screen.findByRole("alert")).textContent).toContain("store down");
    await waitFor(() => expect(screen.getByRole("button", { name: "Remove Beta" })).toBeTruthy()); // the company is back
    expect(start).not.toHaveBeenCalled();
  });

  it("Check: two removals, the first refused while the second is still on its way, then Start: nothing starts", async () => {
    stubSettings();
    const three = flow({ ...READY, companies: [{ company_id: "c1", name: "Acme" }, { company_id: "c2", name: "Beta" }, { company_id: "c3", name: "Gamma" }] });
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(three as never);
    const calls: ((ok: boolean) => void)[] = [];
    const remove = vi.spyOn(api, "removeFlowCompany").mockImplementation((() => new Promise((resolve, reject) => { calls.push((ok) => (ok ? resolve(three) : reject(new Error("500: store down")))); })) as never);
    vi.spyOn(api, "patchArgusFlow").mockResolvedValue(three as never); // the confirmation after a removal that worked
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("check");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Beta" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Gamma" }));
    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    calls[0](false); // the first is refused; the second goes on
    await waitFor(() => expect(remove).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    calls[1](true);
    expect((await screen.findByRole("alert")).textContent).toContain("store down");
    expect(start).not.toHaveBeenCalled();
  });

  it("Companies: a correction form that is open keeps what was typed when a company above it is removed", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = [row("c1", "Acme"), row("c2", "Beta"), row("c3", "Gamma")];
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows, companies: rows.map((r) => ({ company_id: r.company_id, name: r.name })) }) as never);
    heldCompanies([]);
    let answer: (f: unknown) => void = () => undefined;
    const remove = vi.spyOn(api, "removeFlowCompany").mockImplementation((() => new Promise((resolve) => { answer = resolve; })) as never);
    mount("1");
    fireEvent.click(await screen.findByRole("button", { name: "Edit Gamma" }));
    const form = await screen.findByRole("form", { name: "Edit Gamma" });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Gamma Corp" } });
    fireEvent.click(within(screen.getByRole("region", { name: "In this extraction" })).getByRole("button", { name: "Remove Acme" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Remove Acme" })).toBeNull());
    expect((within(screen.getByRole("form", { name: "Edit Gamma" })).getByLabelText("Name") as HTMLInputElement).value).toBe("Gamma Corp");
    await waitFor(() => expect(remove).toHaveBeenCalled());
    answer(flow({ rows: rows.slice(1) })); // the queue of the study is empty again for the next test
    await waitFor(() => expect(screen.getByRole("form", { name: "Edit Gamma" })).toBeTruthy());
  });

  it("Companies: while removals are on their way the page says so beside Continue and Confirm; once the companies are confirmed only the count stays", async () => {
    stubSettings();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ issues: 0, message: "", actions: [] } as never);
    const rows = [row("c1", "Acme"), row("c2", "Beta")];
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows }) as never);
    heldCompanies([]);
    let answer: (f: unknown) => void = () => undefined;
    const remove = vi.spyOn(api, "removeFlowCompany").mockImplementation((() => new Promise((resolve) => { answer = resolve; })) as never);
    mount("1");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Acme" }));
    expect((await screen.findAllByText("Saving the removals…")).length).toBe(2);
    await waitFor(() => expect(remove).toHaveBeenCalled());
    answer(flow({ rows: rows.slice(1) }));
    await waitFor(() => expect(screen.queryByText("Saving the removals…")).toBeNull());
    cleanup();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows, companies_confirmed: true }) as never);
    mount("1");
    const box = await screen.findByRole("region", { name: "In this extraction" });
    expect(within(box).getByText("2 companies")).toBeTruthy();
    expect(within(box).queryByRole("list")).toBeNull(); // the table below lists them
  });
});
