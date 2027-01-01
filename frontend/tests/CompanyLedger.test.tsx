// The company page's Ledger tab (spec company-page, slice 3): one block per topic, search, fact trail; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
import { CompanyLedger } from "../src/features/data_hub/companies/CompanyLedger";
import { countryName } from "../src/lib/country";
import { filingText, inBillions, orderedAxes, relationText, shownAmount, storedText, valueText, webUrl } from "../src/features/data_hub/companies/ledgerFormat";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const money = (value: number, fy = 2025) => ({ value, unit: "USD million", fy });
const FILING = { doc_id: "d1", doc_type: "10-K", fiscal_year: 2025, source_url: "https://sec.example/lin" };
const FACT = (id: number, field: string, fy: number, value: number, extra = {}) => ({
  fact_id: id, field_id: field, label: field, fy, period_end: `${fy}-12-31`, value, unit: "USD million", basis: "", source_kind: "provider",
  source_label: "SEC XBRL filings", status: "auto_accepted", marks: [], ...extra,
});
const HEAD = {
  id: "c-lin", name: "Linde plc", ticker: "LIN", sector: "Materials", country: "Ireland", identifiers: [{ scheme: "ISIN", value: "IE000S9YS762", valid_from: "2026-12-05", valid_to: null }, { scheme: "USER", value: "LIN-OWN", valid_from: "2026-12-05", valid_to: null }, { scheme: "UNIVERSE", value: "LIN-UNIV", valid_from: "2026-12-05", valid_to: null }], parent: null, latest_filing: FILING,
  revenue: money(34000), capex: money(5300), rnd: money(147), capex_pct: 15.5, rnd_pct: 0.4,
};
const CONTENT: Record<string, unknown> = {
  profile: { risks: [{ title: "Energy costs", theme: "Operational" }], risk_count: 12, concentration: { top_segment: { name: "Americas", share_pct: 45 } } },
  activities: {
    classifications: [{ scheme: "NACE2.1", code: "20.11", share_pct: null, basis: "mapped", source: "Company filings", marks: ["mapped"] }, { scheme: "GICS", code: "151010", share_pct: 60, basis: "reported", source: "Company filings", marks: [] }],
    themes: [{ run_id: "theme_1", created_at: "2026-12-01T10:00:00Z" }],
    exposures: [
      { taxonomy_id: "tax_e", taxonomy_version: 1, node_id: "n_a1", node_name: "Stack manufacturing", activity_id: "a1", verdict: "include", exposure_estimate: "significant", share: 0.34, share_low: null, share_high: null, basis: "reported", role: null, run_id: "theme_9", evidence_count: 2 },
      { taxonomy_id: "tax_e", taxonomy_version: 1, node_id: "n_a2", node_name: "Stack service", activity_id: "a2", verdict: "uncertain", exposure_estimate: "minor", share: 0.3, share_low: 0.2, share_high: 0.45, basis: "modelled", role: null, run_id: "theme_9", evidence_count: 1 },
      { taxonomy_id: "tax_e", taxonomy_version: 1, node_id: "n_a3", node_name: "Stack resale", activity_id: "a3", verdict: "include", exposure_estimate: "minor", share: null, share_low: null, share_high: null, basis: null, role: null, run_id: "theme_9", evidence_count: 0 },
    ],
    tracked_themes: [
      { candidate_id: "tc_e", name: "Electrolysers", flag: "new", period: "2026-W49", mention_count: 1, role: null, role_rationale: null, in_company_search: true,
        evidence: [{ activity_id: "a1", content_hash: "h1", keyword: "electrolyser", published_at: null, snippet: "Acme ships electrolysers.", title: "Acme news", url: "https://news.example/acme" }] },
      { candidate_id: "tc_s", name: "Solar PV", flag: "rising", period: "2026-W49", mention_count: 3, role: "supplier", role_rationale: "sells panels", in_company_search: false, evidence: [] },
    ],
    drivers: [
      { driver_id: "drv_cbam", title: "CBAM", kind: "regulation", stage: "in_effect", hits: [
        { source: "exposure", taxonomy_id: "tax_e", taxonomy_version: 1, node_id: "n_c1", node_name: "Cell assembly", scheme: null, code: null, step: 0, direction: "positive", mechanism: "demand", band: "medium", share: 0.4, share_low: null, share_high: null, basis: "reported", run_id: "theme_9" },
        { source: "classification", taxonomy_id: null, taxonomy_version: null, node_id: null, node_name: null, scheme: "HS2022", code: "7208.10", step: 0, direction: "negative", mechanism: "cost", band: "strong", share: null, share_low: null, share_high: null, basis: "mapped", run_id: null },
      ] },
    ],
  },
  trends: {
    years: [2024, 2025], cagr_pct: 2.5,
    series: { revenue: [FACT(1, "prov:strata_sec_xbrl:revenue", 2024, 33000), FACT(2, "prov:strata_sec_xbrl:revenue", 2025, 34000)], capex: [null, FACT(3, "prov:strata_sec_xbrl:capex", 2025, 5300)], rnd: [null, null] },
  },
  finances: { years: [2024, 2025], series: { operating_income: [null, FACT(4, "operating_income", 2025, 9000)], net_debt: [null, null] } },
  segments: { fy: 2025, axes: [{ axis: "segment", fy: 2025, items: [{ name: "Americas", value: 15210, share_pct: 45 }, { name: "EMEA", value: 8550, share_pct: null }] }] },
  relations: {
    out: [{ kind: "supplier_of", company: { id: "c-air", name: "Air Liquide" }, share_pct: 10, source: "Company filings", quote: "We supply Air.", grounded: true, effective_date: "2025-01-01" }],
    in: [{ kind: "parent_of", company: { id: "c-grp", name: "Linde Group" }, share_pct: null, source: "gleif", quote: null, grounded: false, effective_date: "2025-01-01" }],
  },
  transition: { rows: [FACT(5, "tp_capex", 2025, 12, { label: "Green capex share", marks: ["pending_review"], status: "pending_review" })] },
  stewardship: { engagements: [{ engagement_id: "E1", status: null, theme: "Climate" }], votes: [{ meeting_id: "M1", meeting_date: "2026-05-01T00:00:00Z", meeting_type: null, items: 2 }] },
  holdings: { holders: [{ kind: "portfolio", holder_id: "portfolio_msci_world", weight_pct: 0.5, as_of_date: "2026-11-30" }], holders_available: true },
  sources: {
    documents: [{ doc_id: "d1", doc_type: "10-K", title: "Linde 10-K", published_at: "2026-02-20" }],
    runs: [{ run_id: "run1", run_type: "extraction", status: "done", created_at: "2026-12-01T10:00:00Z" }],
    provider_loads: [{ source_label: "SEC XBRL filings", as_of: "2026-12-05" }],
  },
};
const EMPTY: Record<string, unknown> = {
  profile: { risks: [], risk_count: 0, concentration: { top_segment: null } }, activities: { classifications: [], themes: [], tracked_themes: [], exposures: [], drivers: [] },
  trends: { years: [], series: {}, cagr_pct: null }, finances: { years: [], series: {} }, segments: { fy: null, axes: [] },
  relations: { out: [], in: [] }, transition: { rows: [] }, stewardship: { engagements: [], votes: [] },
  holdings: { holders: [], holders_available: false },
  sources: { documents: [], runs: [], provider_loads: [] },
};

const RISKS = [["Data loss incident", "cyber_security"], ["Tax liabilities", "regulation"], ["New data rules", "regulation"]].map(([heading, theme], i) => ({ risk_id: `r${i}`, heading, theme, category: null, mitigations: [] }));
const MEETINGS = [{ meeting_id: "M1", meeting_date: "2026-05-01T00:00:00Z", meeting_type: "Annual", source: "vds", items: [{ item_number: "1", description: "Pay", proponent: null, management_recommendation: "for", vote: "for", against_management: false, rationale: null }] }];

const INVOLVEMENT = {
  year: 2025, newer_year_available: false, collection: "done", collection_error: null, collected_at: "2026-12-29T10:00:00Z", evidence_version: 1, rules_version: 1, unexplained_pct: 0.4, blocks: [], dropped_corrections: [],
  activities: [["gas", "Gas production", "not_involved_derived"], ["coal", "Thermal coal", "involved"]].map(([activity, name, verdict]) => ({ activity, name, verdict, confidence: null, reasons: [], fits: [], items: [], search: null, confirmed: null, changed_since_confirmed: false, evidence_outdated: false })),
};
const openSource = vi.fn();

let content = CONTENT;
let head = HEAD;
let risks: unknown[] = [];
let files: unknown[] = [];
let failing = "";
let calls: string[] = [];
const TRAIL = {
  basis: "", company_id: "c-lin", fact_id: 2, field_id: "prov:strata_sec_xbrl:revenue", period_end: "2025-12-31",
  versions: [{
    fact_id: 2, citations: [{ title: "Linde 10-K", page: 4, role: "primary", grounded: true, quote: "Sales 34,000", source_filename: null, source_url: "https://sec.example/lin", company_id: "c-lin", doc_type: "10-K" }],
    calls: [], calls_state: "none", decisions: [], published: [], load: { source_name: "SEC XBRL filings", fetched_at: "2026-12-05T08:00:00Z" }, status: "auto_accepted", superseded_by: null,
    observation: { source_kind: "provider", value: 34000, unit: "USD million", run_id: null, confidence: null, route: null }, valid_from: "2026-12-05T08:00:00Z", valid_to: null, value: 34000,
  }],
};

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom has none; the trail panel scrolls itself into view
  window.open = vi.fn();
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none
  content = CONTENT;
  head = HEAD;
  risks = RISKS;
  files = [];
  failing = "";
  calls = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), "http://localhost");
    calls.push(url.pathname + url.search);
    if (url.pathname.endsWith("/ledger")) {
      if (failing === url.searchParams.get("tab")) return json({ detail: "database down" }, 500);
      const tab = url.searchParams.get("tab") ?? "profile";
      return json({ head, tab, content: content[tab] });
    }
    if (url.pathname.endsWith("/involvement")) return json(INVOLVEMENT);
    if (url.pathname.endsWith("/risk-factors")) return json({ filing: null, risks });
    if (url.pathname.endsWith("/warroom")) return json({ engagements: content === EMPTY ? [] : [{ engagement_id: "E1", theme: "Climate", status: "open", started_at: "2026-02-01" }] });
    if (url.pathname.endsWith("/history")) return json({ items: [] });
    if (url.pathname.endsWith("/meetings")) return json({ meetings: content === EMPTY ? [] : MEETINGS });
    if (url.pathname.startsWith("/api/ratings/by-company/")) return json(content === EMPTY ? [] : [{ rating_id: "rt1", name: "Plan quality", version: 2, letter: "BBB", score: 60, provisional: false }]);
    if (url.pathname === "/api/portfolio/groups") return json([{ group_id: "g1", name: "Gas watch", kind: "companies", members: ["c-lin"] }, { group_id: "g2", name: "Other", kind: "companies", members: [] }]);
    if (url.pathname === "/api/portfolio/portfolios") return json([{ portfolio_id: "portfolio_msci_world", name: "MSCI World" }]);
    if (url.pathname === "/api/documents/c-lin") return json({ documents: files });
    if (url.pathname === "/api/facts/2/trail") return json(TRAIL);
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const renderLedger = async (query = "") => {
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/companies/c-lin/ledger${query}`]}><PanelHost><CompanyLedger head={head as Parameters<typeof CompanyLedger>[0]["head"]} openSource={openSource} /></PanelHost></MemoryRouter></QueryClientProvider>);
  return screen.findByRole("searchbox", { name: "Search the ledger" });
};
const blocks = () => [...document.querySelectorAll<HTMLDetailsElement>("details.wb-fold")];
const titleOf = (d: HTMLDetailsElement) => d.querySelector("b")!.textContent;
const openOnes = () => blocks().filter((d) => d.open).map(titleOf);
const lineOf = (title: string) => [...blocks().find((d) => titleOf(d) === title)!.querySelectorAll("summary span")].map((s) => s.textContent);

describe("company ledger", () => {
  it("a row of Controversial activities opens its evidence in the panel", async () => {
    await renderLedger("?open=involvement");
    fireEvent.click(screen.getByRole("button", { name: "Thermal coal" }));
    expect(openSource).toHaveBeenCalledWith(expect.objectContaining({ id: "coal", title: "Thermal coal", pane: "Evidence" }));
  });

  it("one block per topic in a fixed order, Financials open, each closed line with a summary and a count", async () => {
    await renderLedger();
    expect(screen.getByRole("heading", { level: 2, name: "Ledger" })).toBeTruthy(); // ten-small-ux-findings AC-56: the h3 of a section has a level 2 above it
    expect(blocks().map(titleOf)).toEqual(["Company", "Financials", "Segments and regions", "Controversial activities", "Risk factors", "Transition values", "Themes and drivers", "Engagement and votes", "Group and supply chain", "Portfolios", "Ratings", "Documents and sources"]);
    expect(openOnes()).toEqual(["Financials"]);
    expect(lineOf("Company")).toEqual(["Ireland\u2003ISIN IE000S9YS762", ""]);
    expect(lineOf("Financials")).toEqual(["Revenue 34.0 USD bn, operating margin 26.5%", "2 years"]);
    expect(lineOf("Segments and regions")).toEqual(["Largest: Americas 45.0%", "1 breakdown"]);
    expect(lineOf("Controversial activities")).toEqual(["Not involved in 1 of 2 activities", "FY2025"]);
    expect(lineOf("Risk factors")).toEqual(["Regulation 2\u2003Cyber security 1", "3 risks"]);
    expect(lineOf("Transition values")).toEqual(["Newest from FY2025", "1 value"]);
    expect(lineOf("Themes and drivers")).toEqual(["Electrolysers\u2003Solar PV\u2003tax_e\u20031 driver", "3 themes"]);
    expect(lineOf("Engagement and votes")).toEqual(["Last engagement 1 Feb 2026\u2003Last AGM 1 May 2026", "1 meeting"]);
    expect(lineOf("Portfolios")).toEqual(["MSCI World 0.50%", "1 portfolio"]);
    expect(lineOf("Ratings")).toEqual(["Plan quality BBB", "1 rating"]);
    expect(lineOf("Documents and sources")).toEqual(["Linde 10-K", "3 sources"]);
    expect(screen.queryByText(/No data yet/)).toBeNull();
  });

  it("the Company block has identifiers, groups and the parent, not the ids of a user's own list", async () => {
    head = { ...HEAD, parent: { id: "c-grp", name: "Linde Group" } } as unknown as typeof HEAD;
    await renderLedger();
    expect(screen.getByText("IE000S9YS762")).toBeTruthy();
    expect(screen.queryByText("LIN-OWN")).toBeNull();
    expect(screen.queryByText("LIN-UNIV")).toBeNull();
    expect(screen.getByText("Gas watch")).toBeTruthy();
    expect(screen.queryByText("Other")).toBeNull();
    expect(screen.getAllByRole("link", { name: "Linde Group", hidden: true })[0].getAttribute("href")).toBe("#/companies/c-grp");
  });

  it("?open= names the open block; one that is not drawn leaves Financials open", async () => {
    await renderLedger("?open=portfolios");
    expect(openOnes()).toEqual(["Portfolios"]);
    cleanup();
    await renderLedger("?open=nonsense");
    expect(openOnes()).toEqual(["Financials"]);
  });

  it("Open all opens every block and then reads Close all", async () => {
    await renderLedger();
    fireEvent.click(screen.getByRole("button", { name: "Open all" }));
    expect(openOnes()).toHaveLength(12);
    fireEvent.click(screen.getByRole("button", { name: "Close all" }));
    expect(openOnes()).toEqual([]);
  });

  it("search keeps the matching rows, and clearing it restores what was open", async () => {
    const box = await renderLedger();
    const shown = () => blocks().filter((d) => !d.hidden).map(titleOf);
    fireEvent.change(box, { target: { value: "Data  loss" } });
    expect(shown()).toEqual(["Risk factors"]);
    expect(openOnes()).toEqual(["Risk factors"]);
    const hidden = (text: string) => screen.getByText(text).closest("[hidden]") !== null;
    expect(["Data loss incident", "Tax liabilities", "New data rules"].map(hidden)).toEqual([false, true, true]);
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(screen.getByRole("status").textContent).toBe("Nothing found for “zzz”.");
    fireEvent.change(box, { target: { value: "risk factors" } });
    expect([shown(), hidden("Tax liabilities")]).toEqual([["Risk factors"], false]); // only the title matches: all its rows stay
    fireEvent.change(box, { target: { value: "cyber security" } });
    expect(["Data loss incident", "Tax liabilities"].map(hidden)).toEqual([false, true]); // a heading matches: only the rows under it stay
    fireEvent.change(box, { target: { value: "2024" } });
    blocks().find((d) => titleOf(d) === "Financials")!.open = false; // closed by hand during the search
    fireEvent.change(box, { target: { value: "" } });
    expect([shown().length, openOnes(), document.querySelectorAll(".ledger [hidden]").length]).toEqual([12, ["Financials"], 0]);
  });

  it("without data only Company and Controversial activities, which can be collected here, are drawn, and the last line names the other topics once", async () => {
    content = EMPTY;
    risks = [];
    await renderLedger();
    expect(blocks().map(titleOf)).toEqual(["Company", "Controversial activities"]);
    expect(openOnes()).toEqual(["Company"]);
    expect(screen.getByText(/No data yet/).textContent).toBe("No data yet: Financials, Segments and regions, Risk factors, Transition values, Themes and drivers, Engagement and votes, Group and supply chain, Portfolios, Ratings, Documents and sources.");
  });

  it("a stored file that no document names is listed and counted", async () => {
    content = EMPTY;
    files = [{ doc_type: "annual_report", filename: "lin-2025.pdf" }];
    await renderLedger();
    expect(screen.getByText("lin-2025.pdf").closest("li")!.textContent).toContain("file stored");
    expect(lineOf("Documents and sources")[1]).toBe("1 source");
  });

  it("clicking a figure opens the fact trail naming SEC XBRL filings", async () => {
    await renderLedger();
    fireEvent.click(screen.getByRole("button", { name: "34.0 bn" }));
    const panel = await screen.findByRole("complementary");
    expect(await within(panel).findByText(/SEC XBRL filings/)).toBeTruthy();
    fireEvent.click(within(panel).getByRole("button", { name: "Linde 10-K, p. 4" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Close" }));
    fireEvent.click(within(panel).getByRole("button", { name: "Close source" }));
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("a citation opens its original page by web address or by file, or says there is none", async () => {
    const cite = TRAIL.versions[0].citations[0];
    const original = { ...cite };
    await renderLedger();
    let loads = 0;
    const openTrail = async () => {
      fireEvent.click((await screen.findAllByRole("button", { name: "34.0 bn" }))[0]);
      loads += 1;
      await waitFor(() => expect(calls.filter((c) => c.includes("/trail")).length).toBe(loads));
      fireEvent.click(await screen.findByRole("button", { name: "Linde 10-K, p. 4" }));
    };
    await openTrail();
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Linde 10-K" })).getByRole("button", { name: "Close" }));
    expect(calls.some((c) => c.includes("/api/originals/web/"))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Close source" }));
    Object.assign(cite, { source_url: null });
    await openTrail();
    expect((await screen.findByRole("alert")).textContent).toContain("has no stored file to open");
    fireEvent.click(screen.getByRole("button", { name: "Close source" }));
    Object.assign(cite, { source_filename: "lin.pdf" });
    await openTrail();
    expect(await screen.findByRole("dialog", { name: /Linde 10-K — p\. 4/ })).toBeTruthy();
    Object.assign(cite, original);
  });

  it("the NACE row carries a mapped label, the GICS row none", async () => {
    await renderLedger();
    const nace = (await screen.findByText("20.11")).closest("tr")!;
    expect(nace.textContent).toContain("mapped");
    expect(screen.getByText("151010").closest("tr")!.querySelector(".ledger-mark")).toBeNull();
    expect(screen.getByRole("link", { name: "theme_1" }).getAttribute("href")).toBe("#/rdLab/run/theme_1");
  });

  it("AC-51/53: Theme exposures sits above Theme runs, with share, evidence, activity and run links", async () => {
    await renderLedger();
    const heading = await screen.findByRole("heading", { name: "Theme exposures" });
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings.indexOf("Theme exposures")).toBeLessThan(headings.indexOf("Theme runs"));
    const rows = within(heading.parentElement!).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([
      ["tax_e v1", "Stack manufacturing", "include", "34 %", "reported", "2 sources", "theme_9"],
      ["tax_e v1", "Stack service", "uncertain", "20–45 %", "modelled", "1 source", "theme_9"],
      ["tax_e v1", "Stack resale", "include", "—", "—", "—", "theme_9"],
    ]);
    expect(within(rows[0]).getByRole("link", { name: "Stack manufacturing" }).getAttribute("href")).toBe("#/rdLab/activities/tax_e/1");
    expect(within(rows[0]).getByRole("link", { name: "theme_9" }).getAttribute("href")).toBe("#/rdLab/run/theme_9");
  });

  it("AC-54: no Theme exposures section without exposures", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), exposures: [] } };
    await renderLedger();
    await screen.findByText("20.11");
    expect(screen.queryByRole("heading", { name: "Theme exposures" })).toBeNull();
  });

  it("the themes block lists the drivers after the theme exposures, one row per hit (spec theme-drivers AC-35)", async () => {
    await renderLedger();
    const heading = await screen.findByRole("heading", { name: "Drivers" });
    const rows = within(heading.parentElement!).getAllByRole("row").slice(1).map((r) => [...r.querySelectorAll("td")].map((td) => td.textContent));
    expect(rows).toEqual([
      ["CBAM", "regulation", "Cell assembly", "positive", "demand", "medium", "40 %"],
      ["CBAM", "regulation", "HS2022 7208.10", "negative", "cost", "strong", "—"],
    ]);
    expect(within(heading.parentElement!).getAllByRole("link", { name: "CBAM" })[0].getAttribute("href")).toBe("#/drivers/drv_cbam");
    const order = [...document.querySelectorAll(".ledger-section h3")].map((h) => h.textContent);
    expect(order.indexOf("Drivers")).toBe(order.indexOf("Theme exposures") + 1);
  });

  it("no Drivers section without hits, and a block with drivers alone is drawn (theme-drivers AC-35b)", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), drivers: [] } };
    await renderLedger();
    expect(screen.queryByRole("heading", { name: "Drivers", hidden: true })).toBeNull();
    cleanup();
    content = { ...EMPTY, activities: { ...(EMPTY.activities as object), drivers: (CONTENT.activities as { drivers: unknown }).drivers } };
    await renderLedger();
    expect(screen.getByRole("heading", { name: "Drivers", hidden: true })).toBeTruthy();
    expect(lineOf("Themes and drivers")).toEqual(["1 driver", ""]);
  });

  it("the themes block lists the tracked themes with role, texts, week and linked evidence", async () => {
    await renderLedger();
    const [electrolysers, solar] = (await screen.findAllByRole("heading", { name: "Tracked themes" }))[0].parentElement!.querySelectorAll(":scope > ul > li");
    expect(electrolysers.textContent).toContain("Electrolysers");
    expect(electrolysers.textContent).toContain("new\u2003no role\u2003also in company search\u20031 text\u20032026-W49");
    expect(within(electrolysers as HTMLElement).getByRole("link", { name: "Acme news" }).getAttribute("href")).toBe("https://news.example/acme");
    expect(solar.textContent).toContain("rising\u2003supplier\u20033 texts\u20032026-W49");
    expect(solar.textContent).not.toContain("also in company search");
  });

  it("the segments block shows a published segment in the unit it was printed in, not as USD million", async () => {
    content = { ...CONTENT, segments: { fy: 2025, axes: [{ axis: "segment", fy: 2025, items: [
      { name: "Grid", value: 6060000000, share_pct: 55, unit: "USD" }, { name: "Generation", value: 5000, share_pct: 45, unit: "EUR million" }] }] } };
    await renderLedger();
    expect(await screen.findByText("6,060,000,000 USD 55.0%")).toBeTruthy();
    expect(screen.getByText("5.00 EUR bn 45.0%")).toBeTruthy();
  });

  it("relations: outgoing and incoming rows, evidence and not-verified mark; transition: pending_review mark", async () => {
    await renderLedger();
    expect(await screen.findByText("We supply Air.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Air Liquide" }).getAttribute("href")).toBe("#/companies/c-air");
    expect(screen.getByText("Subsidiary of")).toBeTruthy();
    expect(screen.getByText("not verified")).toBeTruthy();
    cleanup();
    await renderLedger();
    expect(await screen.findByText("pending review")).toBeTruthy();
  });

  it("a part that cannot be loaded is named, and the rest is shown", async () => {
    failing = "relations";
    await renderLedger();
    expect((await screen.findByRole("alert")).textContent).toContain("database down");
    expect(openOnes()).toEqual(["Financials"]);
    expect(screen.getByText("Not loaded: Group and supply chain.")).toBeTruthy();
    expect(document.querySelector(".ledger-missing")?.textContent ?? "").not.toContain("Group and supply chain");
  });
});

describe("format helpers", () => {
  it("names a country by its code or name, and calls only a report from the SEC a 10-K", () => {
    expect([countryName("DE"), countryName("Germany"), countryName(null)]).toEqual(["Germany", "Germany", null]);
    const report = { doc_id: "d", doc_type: "10-K", fiscal_year: 2025 };
    expect(["https://www.sec.gov/x.htm", null].map((source_url) => filingText({ ...report, source_url }))).toEqual(["10-K FY2025", "Annual report FY2025"]);
  });

  it("puts the breakdowns in one order and writes yes or no", () => {
    expect(orderedAxes(["product_company", "other", "geography", "operating_segment"].map((axis) => ({ axis }))).map((a) => a.axis)).toEqual(["operating_segment", "geography", "product_company", "other"]);
    expect([valueText(true, null), valueText(false, null)]).toEqual(["Yes", "No"]);
  });

  it("reads units, tabs, urls and relation kinds", () => {
    expect(valueText(null, null)).toBe("—");
    expect(valueText("text", "USD")).toBe("text");
    expect(valueText(1234.567, "USD million")).toBe("1.23 USD bn");
    expect(valueText(5, null)).toBe("5");
    expect(webUrl("HTTP://x.org")).toBe("HTTP://x.org");
    expect(webUrl("ftp://x")).toBeNull();
    expect(webUrl(null)).toBeNull();
    expect(relationText("supplier_of", "out")).toBe("Supplies");
    expect(relationText("new_kind", "in")).toBe("new kind");
  });

  it("shows an amount of a billion or more in billions and a smaller one in millions, always with its unit", () => {
    expect(valueText(716924, "USD million")).toBe("716.9 USD bn");
    expect(valueText(-5300, "USD million")).toBe("-5.30 USD bn");
    expect(valueText(999.5, "USD million")).toBe("999.5 USD m");
    expect(valueText(1000, "USD million")).toBe("1.00 USD bn");
    expect(valueText(20.5, "EUR billion")).toBe("20.5 EUR bn");
    expect(valueText(0.5, "€ billions")).toBe("500 EUR m");
    expect(valueText(1596, "million €")).toBe("1.60 EUR bn");
    expect(valueText(1596, "Million €")).toBe("1.60 EUR bn");
    expect(valueText(264.5, "in €m")).toBe("264.5 EUR m");
    expect(valueText(1200, "$m")).toBe("1.20 $ bn");
    expect(valueText(1200, "€ in millions")).toBe("1.20 EUR bn");
    expect(valueText(12280, "in millions")).toBe("12.3 bn");
    expect(valueText(3, "months")).toBe("3 months");
    expect(valueText(12.5, "%")).toBe("12.5 %");
    expect(valueText(4200, "GWh")).toBe("4,200 GWh");
  });

  it("amounts side by side share one unit; a small one among them never reads 0.00", () => {
    expect(inBillions([null, 512, 1200], "USD million")).toBe(true);
    expect(inBillions([512, "n/a"], "USD million")).toBe(false);
    expect(inBillions([5000], "GWh")).toBe(false);
    expect(valueText(512, "USD million", true)).toBe("0.51 USD bn");
    expect(valueText(3.4, "USD million", true)).toBe("0.0034 USD bn");
    expect(valueText(13.4, "USD million", true)).toBe("0.013 USD bn");
    expect(valueText(0, "USD million", true)).toBe("0.00 USD bn");
  });

  it("keeps the stored amount for the tooltip, and rereads an amount sent as text", () => {
    expect(storedText(716924, "USD million")).toBe("716,924 USD million");
    expect(storedText(12.5, "%")).toBeUndefined();
    expect(storedText("yes", "USD million")).toBeUndefined();
    expect(shownAmount("9576 EUR million")).toBe("9.58 EUR bn");
    expect(shownAmount("120 EUR million")).toBe("120 EUR m");
    expect(shownAmount("61 %")).toBe("61 %");
    expect(shownAmount("not disclosed")).toBe("not disclosed");
  });
});
