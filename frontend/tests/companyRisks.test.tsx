// Company risks in Theme Lab (spec company-risks), against a stubbed server. Every company, sentence and number is invented.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, useLocation } from "react-router-dom";
import type { CompanyValue, Effect, ReportedTariffs, Overview, RiskDetail, Theses, Thesis, Work, Years } from "../src/features/rd_lab/risks/api";
import { closest, groupsOf, median, missing, risksOf } from "../src/features/rd_lab/risks/model";
import { RisksNav } from "../src/features/rd_lab/risks/RisksNav";
import { RisksPage } from "../src/features/rd_lab/risks/RisksPage";
import { NamedAsRisk, ThemeRisks } from "../src/features/rd_lab/risks/ThemeRisks";
import { boxes, network } from "../src/features/rd_lab/risks/similarLayout";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";

const AREAS = ["Operations", "Finance and markets", "World and environment"];
const category = (key: string, name: string, area: number, line: Overview["categories"][number]["line"]) => ({ key, name, area: AREAS[area], line, about: `About ${name}` });
const company = (n: number, name: string, sector: string, names: number[]) => ({ company_id: `c${n}`, name, sector, url: `https://example.org/${n}`, names, at: [n / 5, n / 5] as [number, number] });
// tariffs and china go together, fx and debt too
const PAIRS = [[], [80], [5, 10], [5, 10, 60]];
const similarity = { pairs: PAIRS, positions: [[0, 0], [0.1, 0], [1, 1], [0.9, 1]] as [number, number][], merges: [[0, 1, 0.2], [2, 3, 0.4], [4, 5, 1]] as [number, number, number][] };
const OVERVIEW: Overview = {
  areas: AREAS, statements: 12, unread: 1, uncertain: 2, nowhere: 3, nowhere_examples: ["Our past results say little."], losses: 2, losses_companies: 2,
  categories: [category("tariffs", "Tariffs", 2, "costs"), category("china", "Business in China", 2, "volume"), category("fx", "Exchange rates", 1, "price"), category("debt", "Debt", 1, "wacc")],
  companies: [company(1, "Alpha", "Industrials", [0, 1]), company(2, "Beta", "Industrials", [0, 1, 2]), company(3, "Gamma", "Financials", [2, 3]), company(4, "Delta", "Industrials", [0])],
  wording: similarity, naming: { ...similarity, both: PAIRS, by_chance: PAIRS },
};
const WORK: Work = {
  collection: "x", finished_at: "2026-12-28T10:00:00Z", scope: { kind: "all", value: "" }, run: null, years_run: null, losses_companies: 2, decisions: { names: {}, losses: "open" }, companies: 5, open_theses: {},
  sectors: [{ value: "Industrials", name: "Industrials", companies: 3 }, { value: "Financials", name: "Financials", companies: 1 }], themes: [],
};
const RUN = { state: "running" as const, started_by: "pia", started_at: "2026-12-28T10:00:00Z", step: "sort", error: "" };
const DETAIL: RiskDetail = {
  mentions: [{ company: 0, heading: "Tariffs may raise our costs.", wordings: [0] }, { company: 1, heading: "Trade rules change.", wordings: [1] }, { company: 3, heading: "Tariffs hurt us.", wordings: [0] }],
  wordings: [{ heading: "Tariffs may raise our costs.", companies: 2 }, { heading: "Trade rules change.", companies: 1 }],
  measures: { "Higher prices": [{ company: 0, quote: "We raised prices in March." }], Hedging: [{ company: 0, quote: "We hedge." }, { company: 1, quote: "We hedge too." }] },
};
const THESIS: Thesis = {
  id: "t1", title: "Tariffs take a visible part of the profit.", verdict: "partly", why: "One amount.", acts_on: "costs", choice: null, decided_by: null, folder_id: null,
  evidence: [{ side: "for", company_id: "c1", company: "Alpha", url: "https://example.org/1", says: "It cost $90 million.", quote: "Tariffs cost us $90 million." }],
};
const THESES: Theses = { theses: [THESIS], left_out: ["Tariffs fade: the quote does not stand in the report of Beta"], model: "test-model", run: null };

const API = "/api/company-risks";
let answers: Record<string, unknown>;
let calls: { what: string; body: unknown }[];
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const sent = async (what: string) => { await waitFor(() => expect(calls.some((c) => c.what === what)).toBe(true)); return calls.find((c) => c.what === what)!.body; };
const role = (as: string) => setMe({ user_id: "pia", name: "Pia", role: as, approves_own: false } as never);

beforeEach(() => {
  calls = [];
  answers = { [`GET ${API}`]: WORK, [`GET ${API}/overview`]: OVERVIEW, [`GET ${API}/risks/tariffs`]: DETAIL, [`GET ${API}/risks/tariffs/theses`]: THESES, [`GET ${API}/years`]: null };
  role("approver");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const url = new URL(request.url), what = `${request.method} ${url.pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    calls.push({ what, body: request.method === "GET" ? url.search : text ? JSON.parse(text) : null });
    return what in answers ? Response.json(answers[what]) : Response.json({ detail: `no answer for ${what}` }, { status: 404 });
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; });

function Screens() {
  const params = useLocation().pathname.split("/").slice(2).filter(Boolean);
  return <><nav aria-label="Theme Lab"><RisksNav /></nav><RisksPage params={params} /></>;
}
function open(path = "") {
  window.location.hash = `#/risks${path}`;
  render(<QueryClientProvider client={createQueryClient()}><HashRouter><PanelHost><Screens /></PanelHost></HashRouter></QueryClientProvider>);
}
const rows = async (table: string) => within(await screen.findByRole("table", { name: table })).getAllByRole("row").slice(1);

describe("the collection", () => {
  it("starts with the choice whose reports are read", async () => {
    answers[`GET ${API}`] = { ...WORK, collection: null, finished_at: null };
    answers[`POST ${API}/collect`] = WORK;
    open();
    await press(/^One sector/);
    await press("Start collection");
    expect(await sent(`POST ${API}/collect`)).toEqual({ kind: "sector", value: "Industrials" });
  });
  it("shows the step it is at and offers no second start", async () => {
    answers[`GET ${API}`] = { ...WORK, run: RUN };
    open();
    expect(await screen.findByText("Putting the statements into categories")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Collect again" })).toBeNull();
    expect((await rows("Steps"))[2].textContent).toContain("Working");
  });
  it("says why it stopped", async () => {
    answers[`GET ${API}`] = { ...WORK, run: { ...RUN, state: "failed", error: "No risk section could be read." } };
    open();
    expect(await screen.findByText(/No risk section could be read/)).toBeTruthy();
  });
  it("offers a viewer nothing to start", async () => {
    role("viewer");
    open();
    expect(await screen.findByText(/^12 statements from 4 companies. 1 report has no section/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("points every other screen to it before the first one", async () => {
    delete answers[`GET ${API}/overview`];
    open("/all");
    expect((await screen.findByRole("link", { name: "Open Collection" })).getAttribute("href")).toBe("#/risks");
  });
});

describe("the left pane", () => {
  it("counts the candidate and the open theses", async () => {
    answers[`GET ${API}`] = { ...WORK, open_theses: { tariffs: 2 } };
    open("/risk/tariffs/companies");
    expect((await screen.findByRole("link", { name: "All risks 3" })).getAttribute("aria-current")).toBe("true");
  });
  it("counts no candidate that no company stands behind", async () => {
    answers[`GET ${API}`] = { ...WORK, losses_companies: 0 };
    open();
    await rows("Steps");
    expect(screen.getByRole("link", { name: "All risks" })).toBeTruthy();
  });
});

describe("all risks", () => {
  it("lists how many companies name each risk, also of one sector", async () => {
    open("/all");
    await press("Table");
    expect(within((await screen.findByRole("link", { name: "Tariffs" })).closest("tr")!).getByText("3")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Tariffs" }).getAttribute("href")).toBe("#/risks/risk/tariffs/companies");
    fireEvent.change(screen.getByLabelText("Find a risk"), { target: { value: "china" } });
    expect(screen.queryByRole("link", { name: "Tariffs" })).toBeNull();
  });
  it("saves the decision about the candidate", async () => {
    answers[`PUT ${API}/losses`] = { names: {}, losses: "left_out" };
    open("/all");
    await press("Leave it out");
    expect(await sent(`PUT ${API}/losses`)).toEqual({ choice: "left_out" });
  });
});

describe("one risk", () => {
  it("shows who names it, by wording", async () => {
    open("/risk/tariffs/companies");
    expect(await rows("Companies that name it")).toHaveLength(3);
    await press(/^Trade rules change/);
    expect((await rows("Companies that name it")).map((r) => r.textContent)).toEqual([expect.stringContaining("Beta")]);
  });
  it("opens with the sector a field of the table stood for", async () => {
    open("/risk/tariffs/companies?sector=Financials");
    expect(await screen.findByText("0 of 3 companies")).toBeTruthy();
  });
  it("shows the measures, the most frequent kind first", async () => {
    open("/risk/tariffs/measures");
    expect(await screen.findByText("We hedge too.")).toBeTruthy();
    await press(/^Higher prices/);
    expect(screen.getByText("We raised prices in March.")).toBeTruthy();
    expect(screen.queryByText("We hedge.")).toBeNull();
  });
  it("lets a person decide on a thesis and says what the check left out", async () => {
    answers[`PUT ${API}/risks/tariffs/theses/t1`] = THESES;
    open("/risk/tariffs/theses");
    expect(await screen.findByText("1 thesis waits for you")).toBeTruthy();
    expect(screen.getByText("Tariffs cost us $90 million.")).toBeTruthy();
    expect(screen.getByText("Nothing found in the reports.")).toBeTruthy(); // against
    expect(screen.getByText("1 left out by the check")).toBeTruthy();
    await press("Research it");
    expect(await sent(`PUT ${API}/risks/tariffs/theses/t1`)).toEqual({ choice: "research" });
  });
  it("says that proposing costs money and starts nothing by itself", async () => {
    answers[`GET ${API}/risks/tariffs/theses`] = { theses: [], left_out: [], model: "", run: null };
    open("/risk/tariffs/theses");
    expect(await screen.findByText("Uses the language model and costs money.")).toBeTruthy();
    expect(calls.some((c) => c.what.startsWith("POST"))).toBe(false);
  });
  it("calculates with the change a person enters", async () => {
    const shock = { volume: 0, price: 0, costs: 1, capex: 0, interest: 0, wacc: 0 };
    const effects = [0, 1, 3].map((company) => ({ company, revenue: 0, operating_income: -9 - company, operating_income_share: -0.09, free_cash_flow: null, value_share: null }));
    answers[`GET ${API}/risks/tariffs/effect`] = { shock, effects, without_figures: 2, other_model: 1 } satisfies Effect;
    open("/risk/tariffs/model");
    expect((await rows("Effect by sector"))[0].textContent).toBe("Industrials3−9.0%–");
    expect(screen.getByText(/3 companies are calculated; 1 financial and real estate companies need another model, 2 do not report/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Costs, %"), { target: { value: "2.5" } });
    await waitFor(() => expect(calls.some((c) => c.what.endsWith("/effect") && new URLSearchParams(c.body as string).get("costs") === "2.5")).toBe(true));
  });
});

describe("what companies report about tariffs", () => {
  const cost = (n: number, over: Partial<ReportedTariffs["costs"][number]>) => ({ company: n, usd_m: 25, quote: `Tariffs cost ${n}.`, year: 2025, revenue_share: 0.025, income_share: 0.2, operating_income: 100, ...over });
  const show = async (reported?: ReportedTariffs) => {
    answers[`GET ${API}/risks/tariffs/effect`] = { shock: {}, effects: [], without_figures: 0, other_model: 0 } satisfies Effect;
    if (reported) answers[`GET ${API}/tariffs/reported`] = reported;
    open("/risk/tariffs/model");
    await press("What companies report");
  };
  it("sets each cost beside the company's own year, with the sentence", async () => { // AC-27
    await show({ costs: [cost(0, {}), cost(1, { income_share: null, operating_income: -5 }), cost(3, { year: null, revenue_share: null, income_share: null, operating_income: null })], cash: [{ company: 2, quote: "We received a refund." }] });
    const [alpha, beta, delta] = (await rows("Reported tariff cost")).map((r) => r.textContent);
    expect(alpha).toMatch(/^Alpha“Tariffs cost 0.” Report252.5%20.0%100 left in 2025$/);
    expect(beta).toContain("Loss−5 left in 2025");
    expect(delta).toMatch(/––not reported$/);
    expect(within(screen.getByRole("region", { name: "Paid and refunded" })).getByText("We received a refund.")).toBeTruthy();
  });
  it("asks for a new collection when this one is older than the page", async () => {
    await show();
    expect((await screen.findByRole("link", { name: "Open Collection" })).getAttribute("href")).toBe("#/risks");
  });
  it("is offered for tariffs only", async () => {
    answers[`GET ${API}/risks/fx`] = DETAIL;
    answers[`GET ${API}/risks/fx/effect`] = { shock: {}, effects: [], without_figures: 0, other_model: 0 };
    open("/risk/fx/model");
    expect(await screen.findByText(/Every company gets the same change/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "What companies report" })).toBeNull();
  });
});

describe("on the pages of a theme", () => {
  const show = (page: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><HashRouter>{page}</HashRouter></QueryClientProvider>);
  const THEMED: Work = { ...WORK, themes: [{ value: "t0", name: "Cables", companies: 1 }, { value: "t1", name: "Pumps", companies: 2 }] };
  it("shows what sets the companies apart and who is missing", async () => { // AC-28
    answers[`GET ${API}/themes/t1`] = { collected: 4, without_report: 1, companies: [{ company_id: "c1", name: "Alpha", sector: "Industrials", url: "https://example.org/1", risks: [{ key: "china", name: "Business in China", heading: "China matters.", named_by: 2, measure: "We moved a plant." }] }] };
    show(<ThemeRisks taxonomyId="t1" />);
    const [alpha] = await rows("Risks of these companies");
    expect(alpha.textContent).toContain("Business in China 2 of 4China matters.What it does: We moved a plant.");
    expect(screen.getByText("1 company of the theme is missing here: no US annual report is stored.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Collect their risks" })).toBeNull();
  });
  it("leads to Collection with the theme chosen", async () => { // AC-29
    answers[`GET ${API}`] = THEMED;
    show(<ThemeRisks taxonomyId="t1" />);
    expect((await screen.findByRole("link", { name: "Collect their risks" })).getAttribute("href")).toBe("#/risks?theme=t1");
    cleanup();
    answers[`POST ${API}/collect`] = THEMED;
    open("?theme=t1");
    expect((await screen.findByRole("button", { name: /^Companies of a theme/ })).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("The new collection replaces the one you see now: All companies.")).toBeTruthy();
    await press("Start collection");
    expect(await sent(`POST ${API}/collect`)).toEqual({ kind: "theme", value: "t1" });
  });
  it("offers a viewer no collection and says when no company has a report", async () => {
    role("viewer");
    answers[`GET ${API}`] = THEMED;
    show(<ThemeRisks taxonomyId="t1" />);
    expect(await screen.findByText(/2 companies have a stored annual report/)).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
    cleanup();
    show(<ThemeRisks taxonomyId="t9" />);
    expect(await screen.findByText(/None of the companies has a US annual report/)).toBeTruthy();
  });
  it("names the companies that write about a word, each with its sentence", async () => { // AC-30
    answers[`GET ${API}/namers`] = { collected: 4, companies: [{ company_id: "c1", name: "Alpha", sector: "Industrials", url: "https://example.org/1", quote: "Nickel is scarce." }] };
    show(<NamedAsRisk words={["Nickel", "nickel ore"]} />);
    expect(await screen.findByText("1 of 4 annual reports names it in the section on risks.")).toBeTruthy();
    expect(screen.getByText(/Nickel is scarce/)).toBeTruthy();
    expect(calls.find((c) => c.what === `GET ${API}/namers`)!.body).toBe("?word=Nickel&word=nickel%20ore");
  });
  it("says that nobody names it, and that nothing is collected", async () => {
    answers[`GET ${API}/namers`] = { collected: 4, companies: [] };
    show(<NamedAsRisk words={["Yttrium"]} />);
    expect(await screen.findByText(/None of the 4 annual reports names it/)).toBeTruthy();
    cleanup();
    delete answers[`GET ${API}/namers`];
    show(<NamedAsRisk words={["Yttrium"]} />);
    expect(await screen.findByText(/No risks are collected yet/)).toBeTruthy();
  });
});

describe("over the years", () => {
  it("shows what is new and what is no longer named", async () => {
    const moved = (name: string) => [{ company_id: "c1", name, heading: `${name} says so.`, url: "https://example.org/1" }];
    answers[`GET ${API}/years`] = { sector: "Industrials", companies: 3, of: 4, repeated_pct: 90, risks: { tariffs: { counts: [1, 2, 3], added: moved("Alpha"), dropped: [] }, fx: { counts: [2, 2, 2], added: [], dropped: [] } } } satisfies Years;
    open("/sectors");
    await press("Over the years");
    expect(await screen.findByText("Alpha says so.")).toBeTruthy(); // the largest change is open first
    expect(screen.getByText(/1 of 4 companies are left out/)).toBeTruthy();
    await press("Table");
    expect((await rows("Risks over three reports"))[0].textContent).toBe("Tariffs123+2");
  });
});

describe("one company", () => {
  const VALUE: CompanyValue = {
    unit: "USD m", before: 1000, after: 850, steps: [{ folder_id: "f1", cause: "tariffs", change: -100 }, { folder_id: "f1", cause: "pass on", change: -50 }],
    folders: [{ folder_id: "f1", title: "Alpha: Tariffs", risk: "tariffs", counted: true, why_not: "" }, { folder_id: "f2", title: "Alpha: China", risk: "china", counted: false, why_not: "not calculated yet" }],
  };
  it("shows from which steps the value comes and what is not in it", async () => {
    answers[`GET ${API}/companies/c1/value`] = VALUE;
    open("/company/c1/value");
    expect(await screen.findByText(/goes from 1,000 to 850 USD m, −15.0%/)).toBeTruthy();
    expect(screen.getByText(/Business in China: not calculated yet/)).toBeTruthy();
  });
  it("offers only risks without a folder and opens the new one", async () => {
    answers[`GET ${API}/companies/c2/value`] = { ...VALUE, folders: VALUE.folders.slice(0, 1) };
    answers[`POST ${API}/risks/china/companies/c2/research`] = { folder_id: "new" };
    open("/company/c2/research");
    await press("Open a research folder");
    await waitFor(() => expect(window.location.hash).toBe("#/research/new"));
  });
  it("names what companies like it name and it does not", async () => {
    open("/company/c4/named");
    expect((await rows("Risks others name"))[0].textContent).toContain("Business in China");
  });
});

describe("similar risks", () => {
  const risks = risksOf(OVERVIEW);
  it("cuts the tree into groups named after their most frequent risks", () => {
    expect(groupsOf(risks, similarity, 2)).toEqual([{ name: "Tariffs · Business in China", members: [0, 1] }, { name: "Exchange rates · Debt", members: [2, 3] }]);
    expect(groupsOf(risks, similarity, 4)).toHaveLength(4);
  });
  it.each([["the network", () => network(risks, groupsOf(risks, similarity, 2), similarity, 60)], ["the boxes", () => boxes(risks, groupsOf(risks, similarity, 2), similarity.positions)]])("draws groups apart in %s", (_, draw) => {
    const { frames: [a, b], spots } = draw();
    expect(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y).toBe(true);
    expect(spots.filter(Boolean)).toHaveLength(4);
  });
  it("keeps a network of many groups as wide as the screen", () => {
    const categories = Array.from({ length: 40 }, (_, i) => category(`k${i}`, `Some longer name of risk ${i}`, 0, "costs"));
    const many = risksOf({ ...OVERVIEW, categories, companies: OVERVIEW.companies.map((c) => ({ ...c, names: [] })) });
    const alike = { pairs: categories.map((_, i) => Array(i).fill(10)), positions: categories.map((_, i): [number, number] => [i / 40, 0.5]), merges: [] };
    const groups = Array.from({ length: 10 }, (_, g) => ({ name: `Group ${g}`, members: [0, 1, 2, 3].map((n) => 4 * g + n) }));
    expect(network(many, groups, alike, 60).w).toBeLessThan(1150);
  });
  it("finds the companies that name the same rare risks", () => {
    expect(closest(risks, risks.companies[0]).map((c) => c.company.name)[0]).toBe("Beta");
    expect(missing(risks, risks.companies[3], [risks.companies[0], risks.companies[1]]).map((m) => m.category)).toEqual([1, 2]);
    expect([median([]), median([3, 1]), median([5, 1, 2])]).toEqual([null, 2, 2]);
  });
  it.each(["Network", "Tree", "Matrix", "Groups", "Table"])("has a view %s in which the risk can be picked", async (view) => {
    open("/similar/fx");
    await press(view);
    expect((await screen.findAllByText(/Exchange rates/)).length).toBeGreaterThan(0);
  });
  it("offers no tree by line of the model, because lines are fixed", async () => {
    open("/similar");
    await press("Same line of the model");
    expect(screen.queryByRole("button", { name: "Tree" })).toBeNull();
  });
});
