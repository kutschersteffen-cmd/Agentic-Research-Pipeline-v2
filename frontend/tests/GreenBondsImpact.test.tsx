// Green Bonds with a dated list: the overview, the bonds, the changes, one bond, saved results and adding a list. All data is invented.
import { holdOn } from "./hold";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import { pagesToCheck, printedNumber, typedNumber } from "../src/features/argus/projects/green-bonds/impact/checkPages";
import type { PageBox } from "../src/types";
import type { BondImpact, Comparison, FigureToCheck, Impact, ReportedFigure } from "../src/features/argus/projects/green-bonds/impact/impactApi";
import { rangeText, signed } from "../src/features/argus/projects/green-bonds/impact/words";
import type { ArgusProfileOverrides, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const P = "/api/argus/projects/green-bonds";
const G = "/api/argus/green-bonds";
const project: Project = { project_id: "green-bonds", name: "Green Bonds", universe: [], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "gb__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };
const LISTS = [{ portfolio_id: "P", name: "Fund P", dates: [{ as_of_date: "2026-06-30", volume_eur: 20e6, source: "June report" }, { as_of_date: "2025-12-31", volume_eur: 20e6, source: null }] }];

const COVERED = { covered_low: 0.5, covered_high: 0.5 };
const total = (amount: number, bonds: number) => ({ amount, bonds, confirmed: 0, per_million: amount / 20, ...COVERED });
const bond = (over: Partial<BondImpact>): BondImpact => ({ security_id: "a", isin: "XS1", name: "Alpha 2030", issuer: "Alpha", currency: "EUR", nominal: 10e6, market_value_eur: 10e6, share_of_volume: 0.5, state: "counted", level: "bond",
  measures: { ghg_avoided: { amount: 100, ...COVERED } }, uses: {}, regions: {}, doubtful: 0, share_open: 0, ...over });
const BLOCKED = bond({ security_id: "b", isin: "XS2", name: "Beta 2031", issuer: "Beta", state: "not_accessible", level: null, measures: {}, share_of_volume: 0.25 });
const IMPACT: Impact = { portfolio: "Fund P", portfolio_id: "P", as_of_date: "2026-06-30", volume_eur: 20e6, rules: { count_older_bonds: false, highest_avoided_per_million: 3000 }, bonds: [bond({ share_open: 100 }), BLOCKED],
  totals: { ghg_avoided: total(100, 1), re_generation: total(0, 0), re_capacity: total(3, 1), energy_savings: total(0, 0) }, by_level: [{ level: "bond", bonds: 1, avoided: 100 }],
  by_state: [{ state: "counted", bonds: 1, share_of_volume: 0.5 }, { state: "not_accessible", bonds: 1, share_of_volume: 0.25 }], uses: [{ name: "Green Building", share_of_volume: 0.5 }], regions: [] };
const CHANGES = { read_before: 0.4, read_after: 0.9, per_million_before: 0, per_million_after: 5, avoided_before: 0, avoided_after: 100, to_read: 1,
  groups: [{ change: "new", bonds: 1, avoided: 100 }, { change: "gone", bonds: 1, avoided: 0 }, { change: "changed", bonds: 0, avoided: 0 }, { change: "same", bonds: 0, avoided: 0 }],
  bonds: [{ security_id: "a", isin: "XS1", name: "Alpha 2030", issuer: "Alpha", currency: "EUR", change: "new", nominal_before: null, nominal_after: 10e6, avoided_before: null, avoided_after: 100, state: "counted" },
    { security_id: "c", isin: "XS3", name: "Gamma 2027", issuer: "Gamma", currency: "EUR", change: "gone", nominal_before: 1e6, nominal_after: null, avoided_before: null, avoided_after: null, state: "not_read" }] } as unknown as Comparison;
const figure = (over: Partial<ReportedFigure>): ReportedFigure => ({ ref: "f1", field: "ghg_avoided", value: 1000, value_text: null, unit: "tCO2e", category: null, region: null, label: null, reference_amount: 100e6, reference_currency: "EUR",
  document: "alpha.pdf", document_url: "https://example.com/alpha.pdf#page=7", page: 7, quote: "1,000 t", not_counted: null, rule: null, doubt: null, ...over }) as ReportedFigure;
const DETAIL = { security_id: "a", isin: "XS1", name: "Alpha 2030", issuer: "Alpha", currency: "EUR", coupon_pct: 4, maturity: "2030-05-01", issue_size: 100e6, green_label: null, source: "Prospectus",
  held: [{ portfolio_id: "P", portfolio: "Fund P", as_of_date: "2026-06-30", nominal: 10e6 }],
  criteria: { european_label: false, uses: [{ name: "Solar power bought from others", share: 0.4, icma: { scope: "silent", reason: "Purchased electricity is not named", source: "Principles, p. 3" }, eu: { scope: "out_of_scope", reason: "No asset", source: "Art. 4(1)" } }, { name: "Circular products", share: 0.1, icma: { scope: "in_scope", reason: "Circular products", source: "Principles, p. 4" }, eu: { scope: "needs_person", reason: "Only some products", source: "Annex II" } }], operating_costs: { share: 12.54, note: "25 of 200", document: "report.pdf", document_url: null, page: 5, quote: "OPEX 25" }, criteria: [
    { key: "review_after", standard: "icma", name: "External review of the report", status: "met", note: null, said_by: "auditor Beta", document: "report.pdf", document_url: "https://example.com/r.pdf", page: 7, quote: "limited assurance" },
    { key: "selection", standard: "icma", name: "Selection of projects is described", status: "not_verifiable", note: "The documents read do not say it", said_by: null, document: null, document_url: null, page: null, quote: null },
    { key: "eu_factsheet", standard: "eu", name: "European Green Bond factsheet", status: "not_met", note: "No European label", said_by: null, document: null, document_url: null, page: null, quote: null }] },
  checks: [{ key: "exclusions", state: "person", note: "The uses of the proceeds in the report: Gas" }, { key: "conduct", state: "open", note: "No source" }, { key: "label", state: "open", note: "Only the list says so" },
    { key: "documents", state: "fine", note: "alpha.pdf (2026-04)" }, { key: "assignment", state: "person", note: "Nobody has confirmed it" }],
  exclusions: { state: "person", note: "Gas", conduct: "open", conduct_note: "No source", rows: [{ point: "f", name: "Gas", share: 0.6, limit: 0.5, state: "person", uses: ["Natural gas network"] }, { point: "b", name: "Tobacco", share: 0, limit: 0, state: "fine", uses: [] }] },
  pools: [{ pool_id: "alpha-1", confirmed_by: null, name: "Alpha report", level: "bond", relation: "covers", allocated_share: 0.35,
    taxonomy: { uses: [{ name: "Wind farms", share: 0.4, activity: "CCM 4.1-4.3 Solar and wind power", role: "own", level: "evidenced", why: "The technology is the criterion", document: "alpha.pdf", document_url: null, page: 4, quote: "Wind farms" },
      { name: "Hydropower", share: 0.6, activity: "CCM 4.5 Hydropower", role: "own", level: "open", why: "Not stated: run-of-river", document: null, document_url: null, page: null, quote: null }],
    tests: [{ key: "dnsh", level: "claimed", share: 1, why: "A promise", document: "alpha.pdf", document_url: null, page: 5, quote: "no harm" }, { key: "safeguards", level: "open", share: 0, why: null, document: null, document_url: null, page: null, quote: null }],
    ratio: { climate: 0.4, claimed: 0, aligned: 0, enabling: 0.1, transitional: 0, nuclear: 0, gas: 0.25 } },
    figures: [figure({ doubt: "0.003 t of CO2 for each MWh", share_open: true }), figure({ ref: "f2", value: 9000, quote: "", not_counted: "a figure for several years", doubt: "The framework (page 9) promises only the financed share", rule: { number: 1, when: "The figure covers several years", then: "own_line", source: "ICMA handbook, p. 8" } })] }] };
const SUMS = { total: 100, bonds: [{ security_id: "a", name: "Alpha 2030", level: "bond", held_eur: 10e6, allocated_share: 0.35, amount: 100,
  lines: [{ stated: 2857, financed_part: true, reference_amount: 110e6, reference_currency: "USD", reference_eur: 100e6, amount: 100, pages: [{ document: "alpha.pdf", page: 7 }, { document: "alpha.pdf", page: 9 }] }] }] };
const GOALS_NAMED = { bonds: 1, goals: [7, 13, 11, 9, 12, 6, 3].map((goal) => ({ goal, bonds: 1, share_of_volume: 0.5 })) };
const SAVED = { calculation_id: "k1", portfolio_id: "P", as_of_date: "2026-06-30", avoided: 100, per_million: 5, saved_at: "2026-12-25T12:00:00Z", saved_by: "ana", released_by: null, released_at: null };
const LIST_CHECKS = { bonds: [{ security_id: "a", name: "Alpha 2030", share_of_volume: 0.5, checks: DETAIL.checks }, { security_id: "b", name: "Beta 2031", share_of_volume: 0.25, checks: DETAIL.checks.map((c) => ({ ...c, state: "fine" })) }] };
const FINDS = { last_search: { state: "failed", asked_at: "2026-12-25T11:00:00Z" }, finds: [{ find_id: 9, issuer: "Beta", title: "Green bond report 2026", url: "https://beta.example/report.pdf", state: "new", found_at: "2026-12-25T12:00:00Z", decided_by: null },
  { find_id: 8, issuer: "Alpha", title: "Allocation report", url: "https://alpha.example/a.pdf", state: "dismissed", found_at: "2026-12-24T12:00:00Z", decided_by: "ana" }] };

const toCheck = (over: Partial<FigureToCheck>): FigureToCheck => ({ ...figure({}), figure_id: 1, version: 1, pool: "Alpha report", level: "bond", issuer: "Alpha", bonds: 1, held_part: 100, yearly: true, whole_project: false, confirmed_by: null, second_look: null, has_page: true, ...over }) as FigureToCheck;
const FIGURES = { confirmed: 0, total: 400, figures: [toCheck({ doubt: "0.003 t of CO2 for each MWh" }), toCheck({ figure_id: 2, ref: "f2", field: "re_generation", value: 5000, unit: "MWh", held_part: 500 }),
  toCheck({ figure_id: 3, ref: "f3", document: "beta.pdf", page: 2, issuer: "Beta", held_part: 300, quote: "3,000 t" })] };

interface World { grants?: string[]; figures: { figures: FigureToCheck[]; confirmed: number; total: number }; checked: { id: string; body: unknown }[]; lists: unknown; listsStatus?: number; sameAgain: boolean; missing: string[]; boxes: (address: string) => PageBox[]; calls: { method: string; path: string }[] }

function open(page: string, over: Partial<World> = {}): World {
  const w: World = { lists: { portfolios: LISTS }, sameAgain: true, missing: ["A person has confirmed 0 %"], boxes: () => [], calls: [], figures: FIGURES, checked: [], ...over };
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    w.calls.push({ method, path });
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice", roles: w.grants ?? ["holdings_reader"] });
    if (path === "/api/argus/projects") return json({ projects: [{ project_id: "green-bonds", name: "Green Bonds", runs: 0, open_review: 0, companies: 0, covered: 0, rev: 1 }] });
    if (path === P) return json(project);
    if (path === `${G}/portfolios`) return json(w.lists, w.listsStatus);
    if (path === `${G}/impact`) return json(IMPACT);
    if (path === `${G}/impact/sums`) return json(SUMS);
    if (path === `${G}/impact/checks`) return json(LIST_CHECKS);
    if (path === `${G}/bonds/a/reports/alpha-1/confirm`) return new Response(null, { status: 204 });
    if (path === `${G}/report-finds`) return json(FINDS);
    if (path === `${G}/report-finds/schedule`) return json({ enabled: false, interval_hours: 168 });
    if (path === `${G}/report-finds/search`) return json({ job_id: "j" }, 202);
    if (path === `${G}/report-finds/9`) return new Response(null, { status: 204 });
    if (path === `${G}/calculations/k1/release`) return method === "POST" ? new Response(null, { status: 204 }) : json({ missing: w.missing });
    if (path === `${G}/impact/goals`) return json(GOALS_NAMED);
    if (path === `${G}/figures`) return json(w.figures);
    if (path.startsWith(`${G}/figures/`)) {
      w.checked.push({ id: path.split("/").at(-2)!, body: req ? await req.clone().json() : JSON.parse(String(init?.body)) });
      return new Response(null, { status: 204 });
    }
    if (path.endsWith("/boxes")) return json({ boxes: w.boxes(decodeURIComponent((req ? req.url : String(input)).replaceAll("+", " "))) });
    if (path.startsWith(`${G}/reports/`)) return new Response("png", { headers: { "Content-Type": "image/png" } });
    if (path === `${G}/changes`) return json(CHANGES);
    if (path === `${G}/bonds/a`) return json(DETAIL);
    if (path === `${G}/calculations`) return method === "POST" ? json(SAVED, 201) : json({ calculations: [SAVED] });
    if (path === `${G}/calculations/k1`) return json({ ...SAVED, same_again: w.sameAgain });
    if (path === `${G}/lists`) return json({ detail: "Row 2, isin: wrong check digit" }, 422);
    if (path === "/api/runs") return json({ runs: [] });
    return json({});
  }));
  const [address, search = ""] = page.split("?");
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["green-bonds", ...address.split("/").filter(Boolean)]} search={search && `?${search}`} /></PanelHost></QueryClientProvider>);
  return w;
}

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("a user without access to holdings", () => {
  it("sees the pages from before lists existed, is told why, and nothing asks for a list", async () => {
    const w = open("", { grants: [] });
    expect(await screen.findByText(/Lists of bonds show holdings/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add a list of bonds" })).toBeNull();
    expect(w.calls.some((c) => c.path.startsWith(`${G}/impact`))).toBe(false);
  });
});

describe("check figures", () => {
  it("opens the page with the most tonnes and lists the others behind it", async () => {
    open("results?view=check");
    const pages = await screen.findByRole("navigation", { name: "Report pages" });
    expect(within(pages).getAllByRole("link").map((a) => a.textContent)).toEqual(["BetaPage 2, 1 open300 t", "AlphaPage 7, 2 open100 t"]);
    expect(within(pages).getByRole("link", { name: /Beta/ }).getAttribute("aria-current")).toBe("true");
    expect(await screen.findByRole("img", { name: "Page 2" })).toBeTruthy();
  });

  it("confirms every open figure of a page with one click", async () => {
    const plain = FIGURES.figures.map((f) => ({ ...f, doubt: null }));
    const w = open("results?view=check&page=alpha.pdf%3A7", { figures: { ...FIGURES, figures: plain } });
    fireEvent.click(await screen.findByRole("button", { name: "All 2 open figures are right" }));
    await waitFor(() => expect(w.checked).toEqual([{ id: "1", body: {} }, { id: "2", body: {} }]));
    await waitFor(() => expect(window.location.hash).toContain("page=beta.pdf"));
  });

  it("leaves a doubted figure out of the click for all", async () => {
    const third = toCheck({ figure_id: 4, ref: "f4", field: "re_capacity", unit: "MW", value: 3 });
    const w = open("results?view=check&page=alpha.pdf%3A7", { figures: { ...FIGURES, figures: [...FIGURES.figures, third] } });
    fireEvent.click(await screen.findByRole("button", { name: "The 2 figures without a doubt are right" }));
    await waitFor(() => expect(w.checked.map((c) => c.id).sort()).toEqual(["2", "4"]));
  });

  it("says no period for a capacity, which has none", async () => {
    open("results?view=check", { figures: { ...FIGURES, figures: [toCheck({ field: "re_capacity", yearly: false })] } });
    expect(await screen.findByText("This bond")).toBeTruthy();
  });

  it("outlines the other read figures of the page, and a click on one opens it", async () => {
    open("results?view=check&page=alpha.pdf%3A7", { boxes: (text) => (text.includes("5,000") ? [{ l: 0.6, t: 0.6, r: 0.7, b: 0.62 }] : []),
      figures: { ...FIGURES, figures: [toCheck({}), toCheck({ figure_id: 2, ref: "f2", field: "re_generation", value: 5000, unit: "MWh", quote: "5,000 MWh" })] } });
    fireEvent.load(await screen.findByRole("img", { name: "Page 7" }));
    fireEvent.click(await screen.findByTitle(/5,000/));
    await waitFor(() => expect(screen.queryByTitle(/5,000/)).toBeNull());
  });

  it("goes through the figures and answers with single keys", async () => {
    const w = open("results?view=check&page=alpha.pdf%3A7");
    await screen.findByRole("button", { name: /^Right/ });
    fireEvent.keyDown(document.body, { key: "j" });
    fireEvent.keyDown(document.body, { key: "a" });
    await waitFor(() => expect(w.checked).toEqual([{ id: "2", body: {} }]));
  });

  it("takes another number only when it is one, and typing it triggers no key", async () => {
    const w = open("results?view=check&page=alpha.pdf%3A7");
    fireEvent.click(await screen.findByRole("button", { name: /^Other number/ }));
    const input = screen.getByLabelText("Number on the page, in tCO2e");
    fireEvent.change(input, { target: { value: "abc" } });
    expect(screen.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
    fireEvent.keyDown(input, { key: "a" });
    fireEvent.change(input, { target: { value: "1,250.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.checked).toEqual([{ id: "1", body: { value: 1250.5 } }]));
  });

  it("stops a figure only with a reason, and names what the rules doubt", async () => {
    const w = open("results?view=check&page=alpha.pdf%3A7");
    expect((await screen.findByText("0.003 t of CO2 for each MWh")).hasAttribute("data-need")).toBe(true);
    fireEvent.keyDown(document.body, { key: "r" });
    fireEvent.change(await screen.findByLabelText("Why it must not count"), { target: { value: "It is a lifetime figure" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.checked).toEqual([{ id: "1", body: { wrong: "It is a lifetime figure" } }]));
  });

  it("offers nothing to answer once a person confirmed, and links the issuer when ARP has no report", async () => {
    open("results?view=check", { figures: { ...FIGURES, confirmed: 100, figures: [toCheck({ confirmed_by: "ben", has_page: false })] } });
    expect(await screen.findByText("Confirmed by ben")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Right/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Open page 7 at the issuer" })).toBeTruthy();
  });

  it("shows a quote for the investor report as the sentence itself, with nothing to type in", async () => {
    const quote = toCheck({ field: "report_statement", category: "money", value: null, unit: null, held_part: 0, quote: "We finance wind farms." });
    const w = open("results?view=check", { figures: { ...FIGURES, figures: [quote] } });
    expect(await screen.findByText("“We finance wind farms.”")).toBeTruthy();
    expect(screen.getByText("What the money finances")).toBeTruthy();
    fireEvent.keyDown(document.body, { key: "e" });
    expect(screen.queryByRole("button", { name: /^Other number/ })).toBeNull();
    expect(screen.queryByLabelText(/^Number on the page/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Right/ }));
    await waitFor(() => expect(w.checked).toEqual([{ id: "1", body: {} }]));
  });

  it("shows what a statement says, which figure it is about and its sentence, and takes no other number", async () => {
    const stage = toCheck({ figure_id: 5, ref: "f5", field: "impact_stage", category: "f1", value: 60, value_text: "realised", unit: "pct", held_part: 0, quote: "in operation since 2024", label: "Measured output" });
    const use = toCheck({ figure_id: 6, ref: "f6", field: "use_of_proceeds", category: "Green Building", value: 40, unit: "pct", held_part: 0, quote: "40 %" });
    const w = open("results?view=check&page=alpha.pdf%3A7", { figures: { ...FIGURES, figures: [toCheck({ label: "Wind", confirmed_by: "ben" }), stage, use] } });
    const row = (await screen.findByText("“in operation since 2024”")).closest("li")!;
    expect(row.textContent).toContain("How far it has happened");
    expect(row.textContent).toContain("Realised, 60 %\u2003Avoided CO₂, Wind\u2003Measured output");
    expect(row.textContent).not.toContain("for one year");
    expect(within(row).queryByRole("button", { name: /Other number/ })).toBeNull();
    fireEvent.click(within(row).getByRole("button", { name: /Right/ }));
    await waitFor(() => expect(w.checked).toEqual([{ id: "5", body: {} }]));
    expect(screen.getByText("Green Building").closest("li")!.textContent).toContain("40 %");
  });

  it("can be left where scrolling answers with a promise, as in new browsers", async () => {
    Element.prototype.scrollIntoView = (() => Promise.resolve()) as unknown as Element["scrollIntoView"];
    open("results?view=check");
    await screen.findByRole("navigation", { name: "Report pages" });
    expect(cleanup).not.toThrow();
    Reflect.deleteProperty(Element.prototype, "scrollIntoView");
  });

  it("finds the number of a quote that states the value, in whatever unit it is printed", () => {
    expect(printedNumber(6387000, "6,387 3,451,712")).toBe("6,387");
    expect(printedNumber(3451712, "6,387 3,451,712")).toBe("3,451,712");
    expect(printedNumber(296867.7, "2,201,816.4 MWh 296,867.7 tCO2eq")).toBe("296,867.7");
    expect(printedNumber(5, "12 and 14")).toBeNull();
    expect(printedNumber(0, "0")).toBeNull();
  });

  it("reads numbers as an English report prints them", () => {
    expect(["1,250.5", "12 000", "-3", "1.2.3", "12 t", ""].map(typedNumber)).toEqual([1250.5, 12000, -3, null, null, null]);
    expect(pagesToCheck([toCheck({ field: "re_capacity" })])[0].tonnes).toBe(0);
  });
});

describe("overview of a dated list", () => {
  it("shows the result, why bonds have no figure and what changed", async () => {
    open("");
    const figures = await screen.findByLabelText("Key figures");
    expect(figures.textContent).toContain("Avoided CO₂100 t");
    expect(figures.textContent).toContain("Bonds with a figure1of 2 bonds");
    expect(within(figures).getByRole("link", { name: "See the calculation" }).getAttribute("href")).toContain("view=calculation");
    const gap = screen.getByRole("link", { name: "Report blocked" });
    expect(gap.getAttribute("href")).toContain("state=not_accessible");
    expect(await screen.findByRole("link", { name: "See the changes" })).toBeTruthy();
  });

  it("shows averages, upper limits and enabled CO₂ on lines of their own, not in the result", async () => {
    const line = { security_id: "b", bond: "Beta 2031", ref: "f9", label: "Recycled material, 2022-2025", stated: 4000, years: 4, yearly: 1000, amount: 50, document: "beta.pdf", page: 4, share_known: true };
    IMPACT.derived = [
      { ...line, kind: "average" }, { ...line, kind: "upper_limit", ref: "f10", years: 1, amount: 70, share_known: false }, { ...line, kind: "enabled", ref: "f11", years: 1, amount: 900, share_known: false }];
    open("");
    const beside = await screen.findByRole("region", { name: "Not in the total" });
    expect(within(beside).getAllByText(/t a year$/, { selector: "summary" }).map((s) => s.textContent)).toEqual([
      "Upper limit: 70 t a year", "Enabled by grids: 900 t a year", "Average over several years: 50 t a year"]);
    expect(within(beside).getByRole("row", { name: /Beta 2031.*Divided by 4 years.*4,000.*50/, hidden: true })).toBeTruthy();
    expect(within(beside).getAllByText(/Financed part not stated/)).toHaveLength(1);
    expect(screen.getByLabelText("Key figures").textContent).toContain("Avoided CO₂100 t");
    IMPACT.derived = [];
  });

  it("says how much of the avoided CO₂ has happened, with reason and page, on the overview and the bond", async () => {
    const line = { security_id: "a", bond: "Alpha 2030", ref: "f1", label: "Wind farms", document: "report.pdf", quote: "in operation", part: 1 };
    IMPACT.stages = [{ ...line, stage: "realised", part: 0.7, amount: 70, page: 8, why: "Projects with actual production" }, { ...line, stage: "expected", part: 0.3, amount: 30, page: 9, why: "Being built" }];
    open("");
    const stages = await screen.findByRole("region", { name: "Has the avoided CO₂ happened?" });
    expect(within(stages).getByRole("row", { name: /^Realised ?The projects run.* 1 70 70.0 %$/ })).toBeTruthy();
    expect(within(stages).getByRole("row", { name: /^Mixed or not stated.* 0 0 0.0 %$/ })).toBeTruthy();
    expect(within(stages).getByRole("row", { name: /Alpha 2030.*Projects with actual production.*page 8.*70 ?70.0 % of the figure/, hidden: true })).toBeTruthy();
    cleanup();
    open("results?bond=a");
    const own = await screen.findByRole("region", { name: "Has the avoided CO₂ happened?" });
    expect(within(own).getByRole("row", { name: /^Wind farms ?Expected.*Being built.*page 9/ })).toBeTruthy();
    delete IMPACT.stages;
  });

  it("shows the environmental goals and what counts for them beside CO₂", async () => {
    const line = { security_id: "a", bond: "Alpha 2030", ref: "g1", label: "Pallets reused", document: "report.pdf", page: 6, years: 1 };
    IMPACT.goals = [{ goal: "climate", share_of_volume: 0.4, bonds: 2, main_goal_of: 1 }, { goal: "adaptation", share_of_volume: 0.0001, bonds: 1, main_goal_of: 0 }];
    IMPACT.goal_figures = [
      { ...line, measure: "material_reused", kind: "upper_limit", ref: "g2", stated: 4000, years: 4, amount: 700 }, { ...line, measure: "material_reused", kind: "counted", stated: 9000, amount: 238 },
      { ...line, measure: "material_reused", kind: "average", ref: "g3", stated: 60, years: 2, amount: 3 }, { ...line, measure: "drinking_water", kind: "upper_limit", ref: "g4", stated: 5000, amount: 900 }];
    open("");
    const goals = await screen.findByRole("region", { name: "Environmental goals" });
    expect(within(goals).getByRole("row", { name: "Climate protection 40.0 % 1" })).toBeTruthy();
    expect(within(goals).getByRole("row", { name: /Adaptation.*< 0.1 %/ })).toBeTruthy();
    expect([...goals.querySelectorAll("summary")].map((s) => s.textContent)).toEqual([
      "Waste avoided or material reused: 241 t a year, and at most 700 more", "Drinking water supplied: at most 900 m³ a year"]);
    expect(within(goals).getByRole("row", { name: /upper limit; divided by 4 years 4,000 ≤ 700/, hidden: true })).toBeTruthy();
    expect(screen.getByLabelText("Key figures").textContent).toContain("Avoided CO₂100 t");
    delete IMPACT.goals; delete IMPACT.goal_figures;
  });

  it("lists the UN goals, the first six before the others, and gives the amount beside each share", async () => {
    open("");
    const goals = await screen.findByRole("region", { name: "UN goals the reports name" });
    expect(within(goals).getAllByRole("row")).toHaveLength(7);
    fireEvent.click(within(goals).getByRole("button", { name: "Show all 7 goals" }));
    expect(within(goals).getAllByRole("row")).toHaveLength(8);
    expect(goals.textContent).toContain("Reports of 1 of 2 bonds name goals.");
    expect(screen.getByRole("region", { name: "Use of proceeds" }).textContent).toContain("50.0 %EUR 10 m");
  });

  it("shows how each bond adds to the total, with links to the pages", async () => {
    open("results?portfolio=P&day=2026-06-30&view=calculation");
    const row = (await screen.findByRole("link", { name: "Alpha 2030" })).closest("tr")!;
    expect(row.textContent).toContain("EUR 10 m held ÷ EUR 100 m (USD 110 m) in the report × 2,857 t, the financed part × 35.0 % allocated");
    expect(within(row).getAllByRole("link", { name: /^Page/ }).map((a) => a.textContent)).toEqual(["Page 7", "Page 9"]);
    expect(within(row).getByRole("link", { name: "Page 9" }).getAttribute("href")).toContain("view=check");
  });

  it("says what a figure is divided by where the bonds of a report raised more than its amount", async () => {
    const [line] = SUMS.bonds[0].lines as { shared_over?: number }[];
    line.shared_over = 125e6;
    open("results?portfolio=P&day=2026-06-30&view=calculation");
    const row = (await screen.findByRole("link", { name: "Alpha 2030" })).closest("tr")!;
    expect(row.textContent).toContain("EUR 10 m held ÷ EUR 125 m from the bonds of the report, which is more than its EUR 100 m (USD 110 m) × 2,857 t");
    delete line.shared_over;
  });

  it("names the bonds whose report does not state the financed part, on the overview and the bond", async () => {
    open("");
    const line = (await screen.findByText(/^Financed part not stated/)).closest("details")!;
    expect(line.textContent).toContain("Financed part not stated: 100 t of the total, from 1 bond");
    expect(within(line).getByRole("link", { name: "Alpha 2030", hidden: true }).getAttribute("href")).toContain("bond=a");
    cleanup();
    open("results?bond=a");
    expect(await screen.findAllByText("The report does not say that this is the financed part")).toHaveLength(1);
  });

  it("says a measure no report gives is not reported, never zero", async () => {
    open("");
    const row = (await screen.findByText("Energy saved")).closest("tr")!;
    expect(within(row).getByText("Not reported")).toBeTruthy();
  });

  it("saves the result", async () => {
    const w = open("");
    fireEvent.click(await screen.findByRole("button", { name: "Save result" }));
    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(w.calls.some((c) => c.method === "POST" && c.path === `${G}/calculations`)).toBe(true);
  });

  it("names the wrong row of a refused file and keeps the form", async () => {
    open("");
    fireEvent.click(await screen.findByRole("button", { name: "Add a list" }));
    const form = screen.getByRole("region", { name: "Add a list of bonds" });
    fireEvent.change(within(form).getByLabelText("Holdings of"), { target: { value: "2026-09-30" } });
    fireEvent.change(within(form).getByLabelText("Whole portfolio, EUR million"), { target: { value: "20" } });
    fireEvent.submit(form.querySelector("form")!);
    expect((await within(form).findByRole("alert")).textContent).toContain("Row 2, isin: wrong check digit");
  });

  it("says when the lists cannot be loaded instead of looking empty", async () => {
    open("", { lists: { detail: "no database" }, listsStatus: 422 });
    expect(await screen.findByText(/no database/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add a list of bonds" })).toBeNull();
  });

  it("offers a list where there is none", async () => {
    open("", { lists: { portfolios: [] } });
    expect(await screen.findByRole("button", { name: "Add a list of bonds" })).toBeTruthy();
  });
});

describe("results of a dated list", () => {
  it("lists the bonds; a bond without a counted figure has a dash", async () => {
    open("results");
    const row = (await screen.findByRole("link", { name: "Beta 2031" })).closest("tr")!;
    expect(row.textContent).toContain("–");
    expect(within(row).getByText("Report blocked")).toBeTruthy();
  });

  it("filters by the status in the address", async () => {
    open("results?portfolio=P&day=2026-06-30&state=not_accessible");
    expect(await screen.findByRole("link", { name: "Beta 2031" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Alpha 2030" })).toBeNull();
  });

  it("shows new and gone bonds and warns when much was never read", async () => {
    open("results?portfolio=P&day=2026-06-30&view=changes");
    expect(await screen.findByRole("link", { name: "Alpha 2030" })).toBeTruthy();
    expect(screen.getByText(/Compare with care/).textContent).toContain("40.0 %");
    fireEvent.click(screen.getByRole("button", { name: "Gone" }));
    expect(await screen.findByRole("link", { name: "Gamma 2027" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Alpha 2030" })).toBeNull();
  });

  it("has nothing to compare on the first day", async () => {
    open("results?portfolio=P&day=2025-12-31&view=changes");
    expect(await screen.findByText(/no list before/)).toBeTruthy();
  });

  it("shows every figure of a bond with page, quote and why it does not count", async () => {
    open("results?portfolio=P&day=2026-06-30&bond=a");
    await screen.findByText(/EUR 10 m held/);
    const pages = screen.getAllByRole("link", { name: "Page 7" }).map((a) => a.getAttribute("href"));
    expect(pages).toContain("https://example.com/alpha.pdf#page=7");
    expect(screen.getByText("“1,000 t”")).toBeTruthy();
    expect(screen.getByText("Not counted: a figure for several years")).toBeTruthy();
    expect(screen.getByText("The framework (page 9) promises only the financed share").hasAttribute("data-need")).toBe(false); // nothing to do: it does not count
    expect(screen.getByText("Rule 1: ICMA handbook, p. 8")).toBeTruthy();
    const icma = within(screen.getByRole("region", { name: "ICMA Green Bond Principles" }));
    expect(icma.getByText("1 of 2 met")).toBeTruthy();
    expect(icma.getByRole("link", { name: "page 7" }).getAttribute("href")).toBe("https://example.com/r.pdf");
    expect(icma.getByText("Cannot be verified")).toBeTruthy();
    expect(screen.getByText(/Comparison only/)).toBeTruthy();
    const uses = within(screen.getByRole("region", { name: "Uses of the proceeds" }));
    expect(uses.getAllByRole("cell").map((c) => c.textContent)).toEqual(["Solar power bought from others40.0 % of the proceeds", "Not namedPurchased electricity is not namedPrinciples, p. 3", "Out of scopeNo assetArt. 4(1)",
      "Circular products10.0 % of the proceeds", "In scopeCircular productsPrinciples, p. 4", "A person decidesOnly some productsAnnex II"]);
    expect(uses.getByText("A person decides").hasAttribute("data-need")).toBe(true);
    const costs = within(screen.getByRole("region", { name: "Operating costs" }));
    expect(costs.getByText("12.5 % of the allocated proceeds")).toBeTruthy();
    expect(costs.getByText(/25 of 200\. report\.pdf, page 5/)).toBeTruthy();
    expect(screen.getByText("Read from a picture on the page")).toBeTruthy();
    expect(screen.getByText("Not confirmed")).toBeTruthy();
    expect(screen.getByText("Look again: 0.003 t of CO2 for each MWh")).toBeTruthy();
    expect(screen.getByText(/35.0 % of the proceeds are allocated/)).toBeTruthy();
  });

  it.each([["results", "Export Excel", `${G}/impact/workbook`], ["results?portfolio=P&day=2026-06-30&view=saved", "Download", `${G}/calculations/k1/package`],
    ["results?portfolio=P&day=2026-06-30&view=saved", "Draft", `${G}/calculations/k1/report`]])("saves the file the server makes: %s", async (page, button, path) => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:x");
    const w = open(page);
    fireEvent.click(await screen.findByRole("button", { name: button }));
    await waitFor(() => expect(w.calls.some((c) => c.path === path)).toBe(true));
  });

  it.each([[true, "Same result again"], [false, "Gives another result now"]])("calculates a saved result again: %s", async (sameAgain, says) => {
    open("results?portfolio=P&day=2026-06-30&view=saved", { sameAgain });
    fireEvent.click(await screen.findByRole("button", { name: "Calculate again" }));
    await waitFor(() => expect(screen.getByText(says)).toBeTruthy());
  });
});

describe("words", () => {
  it("writes ranges and changes", () => {
    expect([rangeText(0.221, 0.255), rangeText(0.5, 0.501), signed(-379), signed(0.01), signed(34.9)]).toEqual(["22 to 26 %", "50 %", "−379", "0", "+34.9"]);
  });
});

describe("the checks and what people sign", () => {
  it("counts the bonds in order for each check and names those with an excluded activity", async () => {
    open("");
    const section = await screen.findByRole("region", { name: "Checks around the bonds" });
    const row = within(section).getByRole("row", { name: /Excluded activities/ });
    expect(within(row).getAllByRole("cell").slice(1).map((c) => c.textContent)).toEqual(["1", "1", "0"]);
    expect(within(section).getByRole("link", { name: "Alpha 2030" }).getAttribute("href")).toContain("bond=a");
    expect(within(section).getByText("No check changes the total.", { exact: false })).toBeTruthy();
  });

  it("shows the checks of a bond, the use that points to an excluded activity and the proof for the taxonomy", async () => {
    open("results?bond=a");
    const checks = await screen.findByRole("region", { name: "Checks around the bond" });
    expect(within(checks).getAllByText("Needs a person")).toHaveLength(2);
    expect(within(checks).getByText("Natural gas network")).toBeTruthy();
    expect(within(checks).queryByText("Tobacco")).toBeNull();
    const taxonomy = screen.getByRole("region", { name: "EU taxonomy" });
    expect(within(taxonomy).getByRole("row", { name: /^Fossil gas/ }).textContent).toContain("25.0 %");
    expect(within(taxonomy).getByRole("row", { name: /^Hydropower/ }).textContent).toContain("Not stated");
  });

  it("asks once more before a person confirms that a report belongs to the bond", async () => {
    const w = open("results?bond=a");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
    expect(w.calls.some((c) => c.path.endsWith("/confirm"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Yes, confirm" }));
    await waitFor(() => expect(w.calls).toContainEqual({ method: "POST", path: `${G}/bonds/a/reports/alpha-1/confirm` }));
  });

  it("says what keeps a saved result from being released, and offers no button", async () => {
    open("results?view=saved");
    fireEvent.click(await screen.findByRole("button", { name: "What is missing?" }));
    expect(await screen.findByText("A person has confirmed 0 %")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^(Hold to r|R)elease$/ })).toBeNull();
  });

  it("releases a result with nothing missing", async () => {
    const w = open("results?view=saved", { missing: [] });
    fireEvent.click(await screen.findByRole("button", { name: "What is missing?" }));
    await holdOn("Release");
    await waitFor(() => expect(w.calls).toContainEqual({ method: "POST", path: `${G}/calculations/k1/release` }));
  });

  it("searches for new reports on a click, and a person decides about each find", async () => {
    const w = open("results?view=reports");
    fireEvent.click(await screen.findByRole("button", { name: "Search now" }));
    expect(await screen.findByText(/The search engine refused the last search/)).toBeTruthy();
    await waitFor(() => expect(w.calls).toContainEqual({ method: "POST", path: `${G}/report-finds/search` }));
    expect(screen.getAllByRole("button", { name: "Useful" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Useful" }));
    await waitFor(() => expect(w.calls).toContainEqual({ method: "POST", path: `${G}/report-finds/9` }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Search every week" }));
    await waitFor(() => expect(w.calls).toContainEqual({ method: "PUT", path: `${G}/report-finds/schedule` }));
  });
});
