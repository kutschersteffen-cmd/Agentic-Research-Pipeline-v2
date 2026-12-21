// Theme Lab, spec research-workbench slice 6 (AC-48 to AC-57): the pages and libraries a component test can reach, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { redirectHash } from "../src/lib/nav";
import { FLOW_STEPS, describeSteps, flowStepOf, labHref, labSelection } from "../src/lib/themeFlow";
import { FUNNEL_STAGES, funnelCounts, matchKey } from "../src/lib/matchFunnel";
import { flaggedFirst, latestThemes, signalOf } from "../src/lib/themeLab";
import { MatchReview, MatchRun } from "../src/pages/MatchCompanies";
import { ThemeLab } from "../src/pages/ThemeLab";
import { ThemeNew } from "../src/pages/ThemeNew";
import { ActivityTable } from "../src/components/ActivityTable";
import { PanelShowContext } from "../src/lib/contextPanel";
import { SetupButton } from "../src/components/workbench/SetupButton";
import { ThemeLabList } from "../src/components/workbench/ThemeLabList";
import { PanelHost } from "./PanelHost";
import type { CompanyMatch, RadarResponse, RadarTheme, Taxonomy } from "../src/types";

const PERIODS = ["2026-W44", "2026-W45"];
const radarTheme = (id: string, label: string, flag: RadarTheme["flag"], burst: number, over: Partial<RadarTheme> = {}): RadarTheme => ({
  radar_id: id, label, flag, burst, share: 0.1, baseline_share: 0.05, first_period: PERIODS[0], last_period: PERIODS[1], status: "none", candidate: null,
  source_mix: { news: 3 }, company_count: 2, labels: [], history: PERIODS.map((p, i) => ({ period: p, mention_count: 3 + i, share: 0.1, burst })), ...over,
});
const RADAR: RadarResponse = { periods: PERIODS, companies: [], themes: [radarTheme("r1", "Steady one", "steady", 1), radarTheme("r2", "Fast one", "accelerating", 9), radarTheme("r3", "Old", "cooling", 2, { last_period: PERIODS[0] })] };
const tax = (id: string, name: string, version: number, status: "draft" | "ratified" = "ratified") =>
  ({ taxonomy_id: id, name, version, status, derivation_method: "manual", source_notes: "", theme: { name, description: "", activities: [] } }) as unknown as Taxonomy;
const match = (company: string, over: Partial<CompanyMatch> = {}): CompanyMatch => ({
  company_id: company, name: `Company ${company}`, ticker: null, activity_id: "a1", activity_name: "Stacks", verdict: "include", exposure_estimate: "significant", confidence: 0.8,
  adjudicator_rationale: "Because.", citations: [], flagged_for_review: true, generated_at: "2026-12-01T00:00:00Z", ...over,
});

let radar: RadarResponse | Error;
beforeEach(() => {
  radar = RADAR;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.spyOn(api, "getEmergingThemesRadar").mockImplementation(() => (radar instanceof Error ? Promise.reject(radar) : Promise.resolve(radar)));
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [tax("t1", "Alpha", 1), tax("t1", "Alpha", 2, "draft"), tax("t2", "Beta", 1)] } as never);
  vi.spyOn(api, "listDossiers").mockResolvedValue({ items: [] } as never);
  vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
  window.location.hash = "";
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}><PanelHost>{node}</PanelHost></QueryClientProvider>);

describe("the old Theme Lab addresses (AC-56)", () => {
  it("moves #/taxonomy, #/theme and #/theme/<run> and leaves #/taxonomy/theme/<id> alone", () => {
    expect(redirectHash("#/taxonomy")).toBe("#/rdLab/new");
    expect(redirectHash("#/theme")).toBe("#/rdLab/match");
    expect(redirectHash("#/theme/rM")).toBe("#/rdLab/match/rM/review");
    expect(redirectHash("#/taxonomy/theme/x")).toBeNull();
    expect(redirectHash("#/taxonomy/library")).toBeNull();
  });
});

describe("the flow libraries", () => {
  it("has five steps, the graph being part of the second, and Describe alone current before a draft", () => {
    expect(FLOW_STEPS.map((s) => s.label)).toEqual(["Describe", "Activities and value chain", "Material topics", "Check and send", "Extraction schema"]);
    expect(flowStepOf("graph")).toBe("activities");
    expect(flowStepOf("ratify")).toBe("ratify");
    expect(flowStepOf(undefined)).toBe("activities");
    expect(describeSteps().map((s) => s.state)).toEqual(["now", "wait", "wait", "wait", "wait"]);
  });
  it("reads the selection from the address and builds it back", () => {
    expect(labSelection("?theme=t1")).toEqual({ kind: "theme", id: "t1" });
    expect(labSelection("?candidate=r%202")).toEqual({ kind: "candidate", id: "r 2" });
    expect(labSelection("")).toBeNull();
    expect(labHref("candidate", "r 2")).toBe("#/rdLab?candidate=r%202");
  });
  it("lists seven funnel stages and counts only what an endpoint gives", () => {
    expect(FUNNEL_STAGES).toHaveLength(7);
    const counts = funnelCounts({ manifest: { company_count: 20, completed_count: 18 }, results: [match("a"), match("b", { flagged_for_review: false })], layers: 4, pending: 1 });
    expect(counts).toEqual({ Universe: 20, "Pre-screen": null, Read: 18, Exposure: 4, Kept: 2, "Auto-accepted": 1, Review: 1 });
    expect(Object.values(funnelCounts({ manifest: null, results: null, layers: null, pending: null })).every((n) => n === null)).toBe(true);
    expect(matchKey(match("a"))).toBe("a:a1");
  });
  it("shows each theme once at its newest version, flagged candidates first, ", () => {
    expect(latestThemes([tax("t1", "Alpha", 1), tax("t1", "Alpha", 2, "draft"), tax("t2", "Beta", 1)]).map((t) => `${t.taxonomy_id}v${t.version}`)).toEqual(["t1v2", "t2v1"]);
    expect(flaggedFirst(RADAR.themes).map((t) => t.radar_id)).toEqual(["r2", "r1", "r3"]);
    expect(signalOf(" fast ONE ", RADAR.themes)?.radar_id).toBe("r2");
  });
});

describe("Theme Lab (AC-48)", () => {
  const lab = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab canAsk={false} /></PanelHost></QueryClientProvider></MemoryRouter>);
  it("has one New theme button that opens the flow", async () => {
    lab("/rdLab");
    await screen.findByText("Fast one");
    expect(screen.getAllByRole("button", { name: "New theme" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "New theme" }));
    expect(window.location.hash).toBe("#/rdLab/new");
  });
  it("opens a selected candidate in the Theme tab with a signal chart, and a row click names it in the address", async () => {
    lab("/rdLab?candidate=r2");
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(await within(panel).findByRole("heading", { name: "Fast one" })).toBeTruthy();
    expect(within(panel).getByRole("tabpanel", { name: "Theme" }).querySelector("svg")).toBeTruthy();
    fireEvent.click(screen.getByText("Steady one", { selector: "td" }));
    expect(window.location.hash).toBe("#/rdLab?candidate=r1");
  });
});

describe("New theme, Describe (AC-53)", () => {
  it("starts a new draft, a promoted candidate or a copy, and opens the draft at its activities", async () => {
    const create = vi.spyOn(api, "createTaxonomy").mockResolvedValue({ taxonomy_id: "t9" } as never);
    wrap(<ThemeNew />);
    expect(screen.getAllByRole("radio").map((r) => (r as HTMLInputElement).labels?.[0]?.textContent)).toEqual(["New", "Promote candidate", "Copy existing"]);
    const next = () => screen.getByRole("button", { name: /Create|Start|Draft/i }) as HTMLButtonElement;
    expect(next().disabled).toBe(true);
    fireEvent.change(screen.getByRole("textbox", { name: /Name/i }), { target: { value: "Wind" } });
    await waitFor(() => expect(next().disabled).toBe(false));
    fireEvent.click(next());
    await waitFor(() => expect(create).toHaveBeenCalled());
    await waitFor(() => expect(window.location.hash).toBe("#/taxonomy/theme/t9/activities"));
  });
});

describe("Match companies, Funnel (AC-54)", () => {
  it("shows seven stages, a number or a dash each, and Kept as the number of results", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue({ run_id: "rM", run_type: "theme", status: "completed", company_count: 20, completed_count: 20, created_at: "2026-12-01T00:00:00Z", params: {} } as never);
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [match("a"), match("b")] } as never);
    vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("404"));
    vi.spyOn(api, "getThemeReviewQueue").mockResolvedValue({ pending: [{ item_key: "a:a1" }], decided: [] });
    wrap(<MatchRun runId="rM" />);
    const funnel = await screen.findByRole("heading", { level: 2, name: "Funnel" });
    const stages = () => Array.from(funnel.parentElement!.querySelectorAll("ol.tl-funnel > li")).map((li) => li.textContent);
    await waitFor(() => expect(stages()[4]).toBe("Kept2"));
    expect(stages()).toEqual(["Universe20", "Pre-screen—", "Read20", "Exposure—", "Kept2", "Auto-accepted—".replace("—", "0"), "Review1"]);
  });
});

describe("Match review (AC-55)", () => {
  it("lists every assessed company; a row opens Keep and Drop in a decision box and Keep posts once", async () => {
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [match("a"), match("b"), match("c")] } as never);
    const post = vi.spyOn(api, "submitThemeReview").mockResolvedValue({} as never);
    wrap(<MatchReview runId="rM" />);
    const table = await screen.findByRole("table", { name: "Assessed companies" });
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(4));
    fireEvent.click(within(table).getByText("Company b"));
    const panel = screen.getByRole("complementary", { name: "Context" });
    const box = panel.querySelector('[data-box="decision"]')!;
    expect(within(box as HTMLElement).getAllByRole("button").map((b) => b.textContent)).toEqual(["Keep", "Drop"]);
    fireEvent.click(within(box as HTMLElement).getByRole("button", { name: "Keep" }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith("rM", { item_key: "b:a1", decision: "approve" });
  });
});

describe("the activity table (AC-51)", () => {
  it("has Edit, Descope and Delete on each row and marks a descoped one Out of scope", () => {
    const onDescope = vi.fn();
    const base = [{ activity_id: "a1", name: "Stacks", in_scope_description: "In", out_of_scope_description: "", seed_keywords: ["k"] }];
    const props = { activities: base as never, selectedId: null, editingId: null, onSelect: vi.fn(), onEdit: vi.fn(), onDescope, onChange: vi.fn() };
    const { rerender } = render(<ActivityTable {...props} descoped={new Set()} />);
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByRole("button", { name: /Edit/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Delete/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Descope/ }));
    expect(onDescope).toHaveBeenCalledWith("a1");
    expect(props.onSelect).not.toHaveBeenCalled();
    rerender(<ActivityTable {...props} descoped={new Set(["a1"])} />);
    expect(screen.getByText("Out of scope")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Restore/ })).toBeTruthy();
  });
  it("adds an activity as a new row", () => {
    const onChange = vi.fn();
    render(<ActivityTable activities={[]} descoped={new Set()} selectedId={null} editingId={null} onSelect={vi.fn()} onEdit={vi.fn()} onDescope={vi.fn()} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Add activity" }));
    expect(onChange).toHaveBeenCalledWith([expect.objectContaining({ name: "New activity" })]);
  });
});

describe("Setup button", () => {
  it("opens the panel on its Setup tab", () => {
    const show = vi.fn();
    render(<PanelShowContext.Provider value={show}><SetupButton /></PanelShowContext.Provider>);
    fireEvent.click(screen.getByRole("button", { name: "Setup" }));
    expect(show).toHaveBeenCalledWith("setup");
  });
});

describe("Theme Lab's list pane (AC-49)", () => {
  const pane = (hash: string) => wrap(<ThemeLabList hash={hash} onPick={vi.fn()} />);
  it("lists the screens only: no theme and no candidate (Steffen 2026-12-15)", async () => {
    pane("#/rdLab");
    expect(await screen.findByRole("link", { name: "Themes & Radar" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Alpha" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Fast one" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Candidates" })).toBeNull();
  });
  it("shows the steps of Describe, of a draft and of a match run instead of the screens", async () => {
    const { unmount } = pane("#/rdLab/new");
    expect(screen.queryByRole("heading", { name: "Themes" })).toBeNull();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(expect.arrayContaining(["Describe"]));
    unmount();
    vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({ versions: [tax("t1", "Alpha", 1, "draft")] } as never);
    vi.spyOn(api, "getTaxonomySchema").mockRejectedValue(new Error("404"));
    const draft = pane("#/taxonomy/theme/t1/ratify");
    expect(await screen.findByText("Check and send")).toBeTruthy();
    draft.unmount();
    const run = pane("#/rdLab/match/rM/review");
    expect(screen.getByRole("link", { name: "Funnel" }).getAttribute("href")).toBe("#/rdLab/match/rM");
    expect(screen.getByRole("link", { name: "Setup" }).getAttribute("href")).toBe("#/rdLab/match");
    run.unmount();
    pane("#/rdLab/match");
    expect(screen.queryByRole("link", { name: "Funnel" })).toBeNull();
  });
});

describe("New theme, the other two starts (AC-53)", () => {
  const withCandidate = () => {
    radar = { ...RADAR, themes: [radarTheme("r9", "Offshore", "accelerating", 8, { status: "candidate", candidate: { run_id: "rr", theme_id: "tt" } as never })] };
  };
  it("promotes a candidate with a reason", async () => {
    withCandidate();
    const promote = vi.spyOn(api, "promoteEmergingThemeCandidate").mockResolvedValue({ promoted_to_taxonomy_id: "t7" } as never);
    wrap(<ThemeNew />);
    fireEvent.click(screen.getByRole("radio", { name: "Promote candidate" }));
    const select = await screen.findByLabelText("Candidate");
    await waitFor(() => expect(within(select).getByRole("option", { name: "Offshore" })).toBeTruthy());
    fireEvent.change(select, { target: { value: "rr/tt" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Clear burst" } });
    fireEvent.click(screen.getByRole("button", { name: "Promote and draft" }));
    await waitFor(() => expect(promote).toHaveBeenCalledWith("rr", "tt", "Clear burst", null));
    await waitFor(() => expect(window.location.hash).toBe("#/taxonomy/theme/t7/activities"));
  });
  it("says so when a promoted candidate comes back without a draft", async () => {
    withCandidate();
    vi.spyOn(api, "promoteEmergingThemeCandidate").mockResolvedValue({} as never);
    wrap(<ThemeNew />);
    fireEvent.click(screen.getByRole("radio", { name: "Promote candidate" }));
    const select = await screen.findByLabelText("Candidate");
    await waitFor(() => expect(within(select).getByRole("option", { name: "Offshore" })).toBeTruthy());
    fireEvent.change(select, { target: { value: "rr/tt" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Why" } });
    fireEvent.click(screen.getByRole("button", { name: "Promote and draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain("no theme draft");
  });
  it("drafts with the chosen method: the sample industry list, or a company universe and news mining", async () => {
    const create = vi.spyOn(api, "createTaxonomy").mockResolvedValue({ taxonomy_id: "t5" } as never);
    vi.spyOn(api, "uploadUniverse").mockResolvedValue({ path: "runs/_universes/u.json", company_count: 3 } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    wrap(<ThemeNew />);
    const method = screen.getByLabelText("Derivation method") as HTMLSelectElement;
    expect(within(method).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "LLM draft (freeform)", "Industry-anchored (ISIC / input-output)", "News & earnings-call transcript mining",
    ]);
    fireEvent.change(screen.getByLabelText("Theme name"), { target: { value: "Wind" } });
    fireEvent.change(method, { target: { value: "industry_anchored" } });
    fireEvent.click(screen.getByLabelText(/sample input-output industry list/));
    fireEvent.click(screen.getByRole("button", { name: "Draft theme" }));
    await waitFor(() => expect(create).toHaveBeenLastCalledWith(expect.objectContaining({ derivation_method: "industry_anchored", use_sample_io: true, universe_path: null })));
    await waitFor(() => expect(window.location.hash).toBe("#/taxonomy/theme/t5/activities"));
    cleanup();

    wrap(<ThemeNew />);
    fireEvent.change(screen.getByLabelText("Theme name"), { target: { value: "Grid" } });
    fireEvent.change(screen.getByLabelText("Derivation method"), { target: { value: "news_transcript_mining" } });
    fireEvent.click(screen.getByLabelText(/Also search news/)); // off
    const file = new File(["name\nAcme\n"], "u.csv", { type: "text/csv" });
    fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } });
    await screen.findByText(/Loaded 3 companies/);
    fireEvent.click(screen.getByRole("button", { name: "Draft theme" }));
    await waitFor(() => expect(create).toHaveBeenLastCalledWith(expect.objectContaining({ derivation_method: "news_transcript_mining", use_sample_io: false, universe_path: "runs/_universes/u.json", mine_news: false })));
  });
  it("copies a theme under a new name", async () => {
    const create = vi.spyOn(api, "createTaxonomy").mockResolvedValue({ taxonomy_id: "t8" } as never);
    wrap(<ThemeNew />);
    fireEvent.click(screen.getByRole("radio", { name: "Copy existing" }));
    const select = await screen.findByLabelText("Theme to copy");
    await waitFor(() => expect(within(select).getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(select, { target: { value: "t2" } });
    expect((screen.getByLabelText("Theme name") as HTMLInputElement).value).toBe("Beta copy");
    fireEvent.click(screen.getByRole("button", { name: "Draft theme" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ name: "Beta copy", derivation_method: "manual", source_notes: "Copied from Beta v1." })));
  });
});

describe("Match companies, a failed run", () => {
  it("offers Resume and reads the run again", async () => {
    const failed = { run_id: "rM", run_type: "theme", status: "failed", company_count: 20, completed_count: 5, created_at: "2026-12-01T00:00:00Z", params: {} };
    const getRun = vi.spyOn(api, "getRun").mockResolvedValue(failed as never);
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [] } as never);
    vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("404"));
    vi.spyOn(api, "getThemeReviewQueue").mockRejectedValue(new Error("404"));
    const resume = vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);
    wrap(<MatchRun runId="rM" />);
    fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(resume).toHaveBeenCalledWith("rM"));
    await waitFor(() => expect(getRun.mock.calls.length).toBeGreaterThan(1));
  });
});

describe("the activity table, edit and delete", () => {
  it("selects a row, edits and deletes it", () => {
    const onSelect = vi.fn();
    const onEdit = vi.fn();
    const onChange = vi.fn();
    const base = [{ activity_id: "a1", name: "Stacks", in_scope_description: "In", out_of_scope_description: "", seed_keywords: ["k"] }, { activity_id: "a2", name: "Cells", in_scope_description: "", out_of_scope_description: "", seed_keywords: [] }];
    render(<ActivityTable activities={base as never} descoped={new Set()} selectedId="a1" editingId={null} onSelect={onSelect} onEdit={onEdit} onDescope={vi.fn()} onChange={onChange} />);
    fireEvent.click(screen.getByText("Cells", { selector: "td, td *" }));
    expect(onSelect).toHaveBeenCalledWith("a2");
    fireEvent.click(screen.getAllByRole("button", { name: /Edit/ })[0]);
    expect(onEdit).toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole("button", { name: /Delete/ })[0]);
    expect(onChange).toHaveBeenCalledWith([expect.objectContaining({ activity_id: "a2" })]);
  });
});
