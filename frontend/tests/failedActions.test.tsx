/** @vitest-environment jsdom */
// A read or an action the server refuses says why in the server's words, never with the status code in front.
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { useItemDecision } from "../src/lib/useItemDecision";
import { useResume } from "../src/lib/useResume";
import { FailureDetails } from "../src/components/FailureDetails";
import { useRefineThreads } from "../src/components/RefineThread";
import { ReviewControls } from "../src/components/ReviewControls";
import { RunProgress } from "../src/components/RunProgress";
import { UniversePicker } from "../src/components/UniversePicker";
import { ResultsActions } from "../src/features/argus/projects/ResultsActions";
import { AcknowledgeGap } from "../src/features/data_hub/companies/AcknowledgeGap";
import { AddAnswers } from "../src/features/data_hub/companies/AddAnswers";
import { CompanyDocuments } from "../src/features/data_hub/companies/CompanyDocuments";
import { CompanyLedger } from "../src/features/data_hub/companies/CompanyLedger";
import { CompanyPage } from "../src/features/data_hub/companies/CompanyPage";
import { DocumentEscalation } from "../src/features/data_hub/companies/DocumentEscalation";
import { ExportStewardship } from "../src/features/data_hub/companies/ExportStewardship";
import { SetObjective } from "../src/features/data_hub/companies/SetObjective";
import { ApprovedLetters } from "../src/features/stewardiq/review/ApprovedLetters";
import { LayerB } from "../src/features/stewardiq/reporting/StewardReporting";
import { ArgusGlasbox } from "../src/pages/ArgusGlasbox";
import { BackgroundAgents } from "../src/pages/BackgroundAgents";
import { Company } from "../src/pages/Company";
import { SimulatedEsg } from "../src/pages/company/SimulatedEsg";
import { EmergingThemesDetector } from "../src/pages/EmergingThemesDetector";
import { VersionsPanel } from "../src/pages/steward/common";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { TransitionBarrierAssessment } from "../src/pages/TransitionBarrierAssessment";
import type { Project } from "../src/types";
import { NOT_SAVED } from "./noAnswer";

const WHY = "The store is down";
const nothing = () => undefined;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
/** Answers `"METHOD /path"` (matched from the start; a `$` at the end asks for the whole address) with what is given; everything else fails. */
function serve(answers: Record<string, unknown> = {}) {
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const [url, method] = input instanceof Request ? [input.url, input.method] : [String(input), init?.method ?? "GET"];
    const asked = `${method} ${url.replace(/^https?:\/\/[^/]+/, "")}`;
    const key = Object.keys(answers).find((k) => `${asked}$`.startsWith(k));
    return key ? json(answers[key]) : json({ detail: WHY }, 500);
  });
  vi.stubGlobal("fetch", fetch);
}
function show(page: ReactElement) {
  const client = createQueryClient();
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{page}</MemoryRouter></QueryClientProvider>);
}
const click = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const pickFile = (label: string | RegExp) => fireEvent.change(screen.getByLabelText(label), { target: { files: [new File(["a"], "a.csv")] } });
const says = async (text: string | RegExp = WHY) => {
  await waitFor(() => expect(document.body.textContent).toMatch(text));
  expect(document.body.textContent).not.toMatch(/500:|\[object/);
};

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "ada", name: "Ada", role: "approver" });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const RUN = { run_id: "r1", run_type: "calibration", status: "running", company_count: 2, completed_count: 1, failed_count: 0, review_count: 0, estimated_cost_usd: 0, input_tokens: 0, output_tokens: 0 };

it.each([["Taxonomy", /Scan now/, "No scan yet"], ["Calibration", /Check now/, "No scan yet"]])("Background Agents, %s: the empty list, a refused save and a refused start", async (tab, start, empty) => {
  serve({
    "GET /api/runs?": { runs: [] }, "GET /api/taxonomies": { taxonomies: [] },
    "GET /api/taxonomy-researcher/schedule": { enabled: false, interval_hours: 24, taxonomy_ids: null },
    "GET /api/calibration/schedule": { enabled: false, interval_hours: 24 },
  });
  show(<BackgroundAgents />);
  const card = within(await screen.findByRole("region", { name: tab === "Taxonomy" ? "Taxonomy Researcher" : "Calibration Agent" })); // both agents stand on the page, one card each
  expect(await card.findByText(empty)).toBeTruthy();
  fireEvent.click(await card.findByRole("button", { name: /Save schedule/ }));
  await says();
  fireEvent.click(card.getByRole("button", { name: start }));
  await waitFor(() => expect((card.getByRole("button", { name: start }) as HTMLButtonElement).disabled).toBe(false));
  await says();
});

it("a run: its state, its stop and its restart", async () => {
  serve();
  const { unmount } = show(<RunProgress runId="r1" runType="calibration" />);
  await says(/Run status could not be loaded: The store is down\./);
  unmount();
  serve({ "GET /api/runs/r1": RUN });
  const second = show(<RunProgress runId="r1" runType="calibration" />);
  await click(/Cancel run/);
  await says();
  second.unmount();
  serve({ "GET /api/runs/r1": { ...RUN, run_type: "extraction", status: "failed" } });
  show(<RunProgress runId="r1" runType="extraction" />);
  await click(/Resume run/);
  await says();
});

it("resuming one run and several", async () => {
  serve();
  const { result } = renderHook(() => useResume());
  await act(() => result.current.resume("r1"));
  expect(result.current.error).toEqual({ runId: "r1", message: WHY });
  await act(() => result.current.resumeAll(["r1", "r2"]));
  expect(result.current.summary).toContain(WHY);
  expect(result.current.summary).not.toContain("500");
});

it("the threads of Refine", async () => {
  serve();
  const { result } = renderHook(() => useRefineThreads());
  await waitFor(() => expect(result.current.error).toBe("Refine threads could not be loaded: The store is down."));
});

const VOTE = { item_id: "i1", item_number: "1", description: "Elect", date: "2026-05-01", vote: "for", gap_reason: "g" } as never;
const LINE = { theme: "Climate", engagementId: null } as never;
const CONTACT = { contact_id: "c1", points: [{ question: "Why?", answer: null }] } as never;
const ENGAGEMENT = { engagement_id: "e1", escalation_stage: "none", lead: "Ada", objectives: [] } as never;
const PROJECT = { project_id: "esg", name: "ESG" } as unknown as Project;
const DOCS = [{ doc_id: "d1", doc_type: "annual_report", title: "Annual report", published_at: "2026-01-01" }] as never;
const COMPANY = { id: "c1", name: "Occidental", country: "US", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [], identifiers: [], fact_counts: {}, open_review_items: 0, documents: 1, runs: 0, holders: [], holders_available: false };
const POLICY = { active_version: 1, activations: [], versions: [{ version: 1, note: "", created_by: "Bo", created_at: null }, { version: 2, note: "", created_by: "Bo", created_at: null }] } as never;

const REPORT = { report_id: "d1", title: "Deck", status: "plan_ready", output_format: "pptx", output_files: ["deck.pptx"], output_filename: null, created_at: "2026-12-01T00:00:00Z" };
const PLANNED = { "GET /api/reports/d1$": REPORT, "GET /api/reports/d1/plan": { title: "Deck", subtitle: "", sections: [] } };
const OUTLINED = { "GET /api/reports/d1$": { ...REPORT, output_format: "house_deck", status: "storyline_ready" }, "GET /api/reports/d1/findings": { findings: [] }, "GET /api/reports/d1/storyline": { title: "Deck", approved: false, slides: [{ headline: "One", bullets: [] }] } };
const Builder = () => <ReportBuilder openId="d1" onOpen={nothing} onSelection={nothing} />;

it.each<[string, () => ReactElement, (() => unknown) | null, Record<string, unknown>?]>([
  ["failure details", () => <FailureDetails runId="r1" />, null],
  ["an uploaded universe", () => <UniversePicker onResolved={nothing} />, () => pickFile(/Company universe/)],
  ["the results as a file", () => <ResultsActions project={PROJECT} hasRows hasValues />, () => click(/Export CSV/)],
  ["a gap", () => <AcknowledgeGap companyRef="c1" companyId="c1" vote={VOTE} topics={[]} next={null} onClose={nothing} />, () => { type("Reason", "r"); return click("Save"); }],
  ["an answer", () => <AddAnswers companyId="c1" contact={CONTACT} onDone={nothing} />, () => { type("Why?", "r"); return click("Save"); }],
  ["an objective", () => <SetObjective companyId="c1" line={LINE} onClose={nothing} />, () => { type("Objective", "o"); type("Target date", "2027-01-01"); return click("Save"); }],
  ["an escalation", () => <DocumentEscalation companyId="c1" engagement={ENGAGEMENT} meeting={null} onClose={nothing} />, () => { type(/Documented rationale/, "r"); return click("Record escalation"); }],
  ["the Stewardship page as a file", () => <ExportStewardship companyId="c1" name="Oxy" onCancel={nothing} />, () => click("Download")],
  ["a company document", () => <CompanyDocuments companyId="c1" docs={DOCS} />, async () => { await screen.findByText("no file stored"); pickFile(/Upload a file/); }, { "GET /api/documents/": { documents: [] } }],
  ["a company", () => <CompanyPage companyRef="c1" tab={"overview" as never} />, null],
  ["the old company page", () => <Company companyRef="c1" />, null],
  ["the values of a company", () => <Company companyRef="c1" />, null, { "GET /api/companies/c1$": COMPANY }],
  ["simulated values", () => <SimulatedEsg companyRef="c1" />, null],
  ["the scan schedule", () => <EmergingThemesDetector />, () => click(/Save schedule/), { "GET /api/emerging-themes/schedule": { enabled: false, interval_hours: 24 } }],
  ["a scan", () => <EmergingThemesDetector />, async () => { pickFile(/Company universe/); await screen.findByText(/Loaded 2 companies/); await click(/^Scan for emerging themes/); }, { "POST /api/universe": { path: "u.csv", company_count: 2 } }],
  ["saving a policy version", () => <VersionsPanel policyId={"weights" as never} info={POLICY} workingCopy={{}} dirty actor="Ada" onSaved={nothing} onLoad={nothing} onActivated={nothing} />, () => click(/Save as new version/)],
  ["activating a policy version", () => <VersionsPanel policyId={"weights" as never} info={POLICY} workingCopy={{}} dirty={false} actor="Ada" onSaved={nothing} onLoad={nothing} onActivated={nothing} />, () => click(/Activate/)],
  ["a barrier cell", () => <TransitionBarrierAssessment params={["propose", "S1", "EU"]} />, null],
  ["a sector pathway", () => <TransitionBarrierAssessment params={["pathways", "Steel"]} />, null],
  ["marking an approved letter as sent", () => <ApprovedLetters />, () => click("Mark as sent"), { "GET /api/stewardship/drafts": { drafts: [{ draft_id: "d", issue_id: "x", company: "Oxy", theme: "climate", type: "letter", interaction_type: "letter", style_flags: [], status: "approved", history: [] }] }, "GET /api/engagement/desk/engagements": { engagements: [] } }],
  ["saving a plan", () => <Builder />, () => click(/Save plan changes/), PLANNED],
  ["rendering a plan", () => <Builder />, () => click(/Render pptx/), PLANNED],
  ["saving a storyline", () => <Builder />, () => click("Save"), OUTLINED],
  ["approving a storyline", () => <Builder />, () => click(/Approve/), OUTLINED],
  ["discarding a draft report", () => <Builder />, async () => { await click("Discard"); fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Discard" })); }, { ...PLANNED, "GET /api/reports$": { reports: [REPORT] } }],
  ["the data for a report", () => <Builder />, () => pickFile(/dataset/i)],
  ["the disclosure text", () => <LayerB />, async () => { await click(/Generate/); }],
  ["saving the disclosure text", () => <LayerB />, async () => { await click(/Generate/); await waitFor(() => expect((screen.getByRole("button", { name: /^Save/ }) as HTMLButtonElement).disabled).toBe(false)); await click(/^Save/); }, { "POST /api/stewardship/reporting/layer-b$": { markdown: "Text", framework: "fir", toggles: {}, e8_flags: [] } }],
  ["a decision", () => <ReviewControls runId="r1" itemKey="k" onDone={nothing} submitFn={() => Promise.reject(new Error(`500: ${WHY}`))} />, () => click(/Approve/)],
  ["the history of a decision", () => <ReviewControls runId="r1" itemKey="k" onDone={nothing} historyFn={() => Promise.reject(new Error(`500: ${WHY}`))} submitFn={async () => undefined} />, () => click(/History/i)],
])("%s", async (_name, page, act, answers) => {
  serve(answers);
  show(page());
  if (!act) return says();
  await new Promise((r) => setTimeout(r, 50)); // reads that are not given fail first, so only a new message counts for the action
  const told = () => document.body.textContent!.split(WHY).length;
  const before = told();
  await act();
  await waitFor(() => expect(told()).toBeGreaterThan(before));
  await says();
});

it("offers to approve the slide that holds a download back, and says why another download failed", async () => {
  const deck = { report_id: "d1", title: "Deck", status: "completed", output_format: "house_deck", output_files: ["deck.pptx"], output_filename: "deck.pptx", created_at: "2026-12-01T00:00:00Z" };
  serve({ "GET /api/reports/d1$": deck, "GET /api/reports/d1/findings": { findings: [] }, "GET /api/reports/d1/storyline": { title: "Deck", approved: true, slides: [] } });
  const answer = globalThis.fetch;
  const download = vi.fn().mockResolvedValueOnce(json({ detail: "Slide 2 needs review" }, 409)).mockResolvedValue(json({ detail: WHY }, 500));
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => (String(input).includes("/download") ? download() : answer(input, init)));
  show(<Builder />);
  fireEvent.click(await screen.findByRole("link", { name: "Download PPTX" }));
  expect(await screen.findByText("Slide 2 needs review.")).toBeTruthy();
  await click("Approve slide 2");
  await says();
});

it("Progress whose read failed gives the reason and no count", async () => {
  serve({ "GET /api/runs?": { runs: [{ run_id: "r1", run_type: "extraction", status: "cancelled", created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:05:00Z" }] } });
  show(<ArgusGlasbox runId="r1" />);
  await says("Run progress could not be loaded: The store is down");
  expect(document.body.textContent).not.toMatch(/0 companies|0\/0|before a company was finished|Loading the progress/);
});

it("the company ledger names what is missing", async () => {
  serve();
  show(<CompanyLedger head={{ id: "c1", name: "Acme", identifiers: [] } as never} />);
  await says("Some of the ledger could not be loaded: The store is down");
});

const ITEM = { run_id: "r1", item_key: "k", kind: "field", state: "open", escalated: false, decision: null } as never;
const CONTEXT = { etag: "e", evidence: [], decisions: [], documents: [], blind: false } as never;

it("a decision on a review value", async () => {
  serve();
  const { result } = renderHook(() => useItemDecision(ITEM, CONTEXT, nothing));
  await act(async () => result.current.decide("approve"));
  await waitFor(() => expect(result.current.error).toBe(WHY));
});

it("a decision on a run item, also when someone was faster", async () => {
  serve({ "GET /api/review/runs/r1/items/k/context": CONTEXT });
  const answer = globalThis.fetch;
  let status = 409;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => (init?.method === "POST" ? Promise.resolve(json({ detail: WHY }, status)) : answer(input, init)));
  show(<ReviewControls runId="r1" itemKey="k" item={ITEM} onDone={nothing} />);
  await click("Accept");
  const submit = async () => {
    await waitFor(() => expect((screen.getByRole("button", { name: "Submit" }) as HTMLButtonElement).disabled).toBe(false));
    await click("Submit");
  };
  await submit();
  expect(await screen.findByRole("button", { name: "Reload" })).toBeTruthy(); // the code still decides what is offered
  await says();
  expect(document.body.textContent).not.toContain("409");
  status = 500;
  await submit();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Reload" })).toBeNull());
  await says();
});

it("says directly below the button that a slide could not be approved, where nothing was said before (spec recheck-findings, AC-50)", async () => {
  const deck = { report_id: "d1", title: "Deck", status: "completed", output_format: "house_deck", output_files: ["deck.pptx"], output_filename: "deck.pptx", created_at: "2026-12-01T00:00:00Z" };
  serve({ "GET /api/reports/d1$": deck, "GET /api/reports/d1/findings": { findings: [] }, "GET /api/reports/d1/storyline": { title: "Deck", approved: true, slides: [] } });
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes("/download")) return json({ detail: "Slide 2 needs review" }, 409);
    if (String(input).endsWith("/approve")) throw new TypeError("Failed to fetch");
    return answer(input, init);
  });
  show(<Builder />);
  fireEvent.click(await screen.findByRole("link", { name: "Download PPTX" }));
  await click("Approve slide 2");
  const line = await screen.findByText(NOT_SAVED);
  expect(line.getAttribute("role")).toBe("alert");
  expect(line.previousElementSibling).toBe(screen.getByRole("button", { name: "Approve slide 2" }));
  expect(document.body.textContent).not.toContain("Failed to fetch");
});
