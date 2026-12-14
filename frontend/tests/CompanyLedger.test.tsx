// Company Ledger page (spec company-data-model slice 7): list, side-by-side ledger, ten tabs, fact trail; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
import { CompanyLedger } from "../src/features/data_hub/companies/CompanyLedger";
import { ledgerTab, relationText, valueText, webUrl } from "../src/features/data_hub/companies/ledgerFormat";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const money = (value: number, fy = 2025) => ({ value, unit: "USD million", fy });
const FILING = { doc_id: "d1", doc_type: "10-K", fiscal_year: 2025, source_url: "https://sec.example/lin" };
const row = (id: number, name: string, ticker: string, rev: number | null, extra = {}) => ({
  id, name, ticker, country: "Ireland", sector: "Materials", latest_filing: FILING,
  revenue: rev == null ? null : money(rev), capex: rev == null ? null : money(rev / 10), rnd: null,
  capex_pct: rev == null ? null : 10, rnd_pct: null, top_segment: rev == null ? null : { name: "Americas", share_pct: 45 }, ...extra,
});
const LIST = { total: 3, rows: [row("c-lin", "Linde plc", "LIN", 34000), row("c-air", "Air Liquide", "AI", 12000, { country: "France" }), row("c-zed", "Zed Corp", "ZED", null, { latest_filing: null })] };

const FACT = (id: number, field: string, fy: number, value: number, extra = {}) => ({
  fact_id: id, field_id: field, label: field, fy, period_end: `${fy}-12-31`, value, unit: "USD million", basis: "", source_kind: "provider",
  source_label: "STRATA SEC XBRL", status: "auto_accepted", marks: [], ...extra,
});
const HEAD = {
  id: "c-lin", name: "Linde plc", ticker: "LIN", sector: "Materials", country: "Ireland", identifiers: [{ scheme: "ISIN", value: "IE000S9YS762", valid_from: "2026-12-05", valid_to: null }, { scheme: "USER", value: "LIN-OWN", valid_from: "2026-12-05", valid_to: null }, { scheme: "UNIVERSE", value: "LIN-UNIV", valid_from: "2026-12-05", valid_to: null }], parent: null, latest_filing: FILING,
  revenue: money(34000), capex: money(5300), rnd: money(147), capex_pct: 15.5, rnd_pct: 0.4,
};
const CONTENT: Record<string, unknown> = {
  profile: { risks: [{ title: "Energy costs", theme: "Operational" }], risk_count: 12, concentration: { top_segment: { name: "Americas", share_pct: 45 } } },
  activities: {
    classifications: [{ scheme: "NACE2.1", code: "20.11", share_pct: null, basis: "mapped", source: "strata", marks: ["mapped"] }, { scheme: "GICS", code: "151010", share_pct: 60, basis: "reported", source: "strata", marks: [] }],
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
  finances: { years: [2025], series: { operating_income: [FACT(4, "operating_income", 2025, 9000)], net_debt: [null] } },
  segments: { fy: 2025, axes: [{ axis: "segment", items: [{ name: "Americas", value: 15210, share_pct: 45 }, { name: "EMEA", value: 8550, share_pct: null }] }] },
  relations: {
    out: [{ kind: "supplier_of", company: { id: "c-air", name: "Air Liquide" }, share_pct: 10, source: "strata", quote: "We supply Air.", grounded: true, effective_date: "2025-01-01" }],
    in: [{ kind: "parent_of", company: { id: "c-grp", name: "Linde Group" }, share_pct: null, source: "gleif", quote: null, grounded: false, effective_date: "2025-01-01" }],
  },
  transition: { rows: [FACT(5, "tp_capex", 2025, 12, { label: "Green capex share", marks: ["pending_review"], status: "pending_review" })] },
  stewardship: { engagements: [{ engagement_id: "E1", status: null, theme: "Climate" }], votes: [{ meeting_id: "M1", meeting_date: "2026-05-01T00:00:00Z", meeting_type: null, items: 2 }] },
  holdings: { holders: [{ kind: "portfolio", holder_id: "portfolio_msci_world", weight_pct: 0.5, as_of_date: "2026-11-30" }], holders_available: true },
  sources: {
    documents: [{ doc_id: "d1", doc_type: "10-K", title: "Linde 10-K", published_at: "2026-02-20" }],
    runs: [{ run_id: "run1", run_type: "extraction", status: "done", created_at: "2026-12-01T10:00:00Z" }],
    provider_loads: [{ source_label: "STRATA SEC XBRL", as_of: "2026-12-05" }], argus_ledger: "LIN",
  },
};
const EMPTY: Record<string, unknown> = {
  profile: { risks: [], risk_count: 0, concentration: { top_segment: null } }, activities: { classifications: [], themes: [], tracked_themes: [], exposures: [], drivers: [] },
  trends: { years: [], series: {}, cagr_pct: null }, finances: { years: [], series: {} }, segments: { fy: null, axes: [] },
  relations: { out: [], in: [] }, transition: { rows: [] }, stewardship: { engagements: [], votes: [] },
  holdings: { holders: [], holders_available: false },
  sources: { documents: [], runs: [], provider_loads: [], argus_ledger: null },
};

let content = CONTENT;
let head: unknown = HEAD;
let calls: string[] = [];
const TRAIL = {
  basis: "", company_id: "c-lin", fact_id: 2, field_id: "prov:strata_sec_xbrl:revenue", period_end: "2025-12-31",
  versions: [{
    fact_id: 2, citations: [{ title: "Linde 10-K", page: 4, role: "primary", grounded: true, quote: "Sales 34,000", source_filename: null, source_url: "https://sec.example/lin", company_id: "c-lin", doc_type: "10-K" }],
    decisions: [], load: { source_name: "STRATA SEC XBRL", fetched_at: "2026-12-05T08:00:00Z" }, status: "auto_accepted", superseded_by: null,
    observation: { source_kind: "provider", value: 34000, unit: "USD million", run_id: null, confidence: null, route: null }, valid_from: "2026-12-05T08:00:00Z", valid_to: null, value: 34000,
  }],
};

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom has none; the trail panel scrolls itself into view
  window.open = vi.fn();
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none
  content = CONTENT;
  head = HEAD;
  calls = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), "http://localhost");
    calls.push(url.pathname + url.search);
    if (url.pathname === "/api/company-list") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const country = url.searchParams.get("country");
      const rows = LIST.rows.filter((r) => r.name.toLowerCase().includes(q) && (!country || r.country === country));
      return json({ total: rows.length, rows, countries: ["France", "Ireland", "Japan"] }); // Japan: a country no loaded row has
    }
    if (url.pathname.endsWith("/ledger")) {
      if (url.pathname.includes("missing")) return json({ detail: "Company not found" }, 404);
      const tab = url.searchParams.get("tab") ?? "profile";
      return json({ head, tab, content: content[tab] });
    }
    if (url.pathname === "/api/design-studio/frameworks/fw_climate_transition/company-refs") {
      return json({ framework_id: "fw_climate_transition", refs: ["isin_IE000S9YS762"] });
    }
    if (url.pathname === "/api/facts/2/trail") return json(TRAIL);
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Where() {
  const l = useLocation();
  return <output data-testid="where">{l.pathname + l.search}</output>;
}
const renderAt = (path: string) =>
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><PanelHost><CompanyLedger companyRef={path.split("/")[2]?.split("?")[0]} /></PanelHost><Where /></MemoryRouter></QueryClientProvider>);

describe("company list", () => {
  it("AC-106: headers, rows by revenue, amounts in USD million with the fiscal year", async () => {
    renderAt("/companies");
    const table = await screen.findByRole("table");
    const heads = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Company", "Revenue", "Top segment", "Capex", "R&D"]);
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("Linde plc");
    expect(rows[0].textContent).toContain("34,000 USD m");
    expect(rows[0].textContent).toContain("FY2025");
    expect(rows[0].textContent).toContain("LIN · Ireland · 10-K FY2025");
    expect(rows[0].textContent).toContain("10.0%");
    expect(rows[0].textContent).toContain("Americas 45.0%");
    expect(rows[2].textContent).toContain("Zed Corp");
    expect(rows[2].textContent).toContain("—");
  });

  it("AC-107: search narrows the rows; at 1100 px a click shows the ledger beside the list and the URL stays", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    renderAt("/companies");
    fireEvent.change(await screen.findByPlaceholderText("Name, ticker or ISIN"), { target: { value: "Linde" } });
    await waitFor(() => expect(screen.queryByText("Air Liquide")).toBeNull());
    expect(calls.some((c) => c.includes("q=Linde"))).toBe(true);
    fireEvent.click(screen.getByText("Linde plc"));
    expect(await screen.findByRole("tab", { name: "Profile & risks" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Linde plc", level: 2 })).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/companies");
    expect(screen.getByText("Energy costs")).toBeTruthy();
  });

  it("below 1100 px a click anywhere on the row opens the company's page, and no ledger opens beside the list", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    renderAt("/companies");
    const link = await screen.findByRole("link", { name: "Linde plc" });
    expect(link.getAttribute("href")).toBe("#/companies/c-lin");
    fireEvent.click(screen.getByText("34,000 USD m"));
    expect(window.location.hash).toBe("#/companies/c-lin");
    expect(screen.queryByRole("tablist")).toBeNull();
    window.location.hash = "";
  });

  it("the country filter sends the country, and Show more asks for another page", async () => {
    renderAt("/companies");
    await screen.findByRole("table");
    expect(screen.getByRole("option", { name: "Japan" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "France" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Country"), { target: { value: "France" } });
    await waitFor(() => expect(calls.some((c) => c.includes("country=France"))).toBe(true));
    await waitFor(() => expect(screen.queryByText("Linde plc")).toBeNull());
  });

  it("shows Show more while the page is shorter than the total, and an empty result as text", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (i: RequestInfo | URL) => {
      const q = new URL(urlOf(i), "http://localhost").searchParams.get("q");
      return json(q ? { total: 0, rows: [] } : { total: 120, rows: LIST.rows });
    }));
    renderAt("/companies");
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    await waitFor(() => expect(screen.getAllByRole("row").length).toBe(4));
    fireEvent.change(screen.getByPlaceholderText("Name, ticker or ISIN"), { target: { value: "zzz" } });
    expect(await screen.findByText("No company matches.")).toBeTruthy();
  });

  it("shows the API error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "boom" }, 500)));
    renderAt("/companies");
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});

describe("company ledger", () => {
  it("AC-254b: links Open in Design Studio with the isin_ ref when the Climate transition framework has the company", async () => {
    renderAt("/companies/c-lin");
    const link = await screen.findByRole("link", { name: "Open in Design Studio" });
    expect(link.getAttribute("href")).toBe("#/transition/company/isin_IE000S9YS762");
    cleanup();
    head = { ...HEAD, identifiers: [] };
    renderAt("/companies/c-lin");
    await screen.findByRole("heading", { name: "Linde plc", level: 1 });
    await waitFor(() => expect(calls.some((c) => c.endsWith("/company-refs"))).toBe(true));
    expect(screen.queryByRole("link", { name: "Open in Design Studio" })).toBeNull();
    expect(calls.some((c) => c.includes("/framework") && c.includes("/companies/"))).toBe(false);
  });

  it("AC-108: head with figures and percentages, the ten tabs in order, Filing link", async () => {
    renderAt("/companies/c-lin");
    expect(await screen.findByRole("heading", { name: "Linde plc", level: 1 })).toBeTruthy();
    expect(screen.getByText("LIN · Materials · Ireland · 10-K FY2025")).toBeTruthy();
    const head = screen.getByText("Revenue").closest("dl")!;
    expect(head.textContent).toContain("34,000 USD m");
    expect(head.textContent).toContain("15.5%");
    expect(head.textContent).toContain("0.4%");
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "Profile & risks", "Activities & themes", "Trends", "Finances", "Segments", "Group & supply chain", "Transition", "Stewardship", "Holdings", "Sources",
    ]);
    const filing = screen.getByRole("link", { name: "Filing ↗" });
    expect(filing.getAttribute("href")).toBe("https://sec.example/lin");
    expect(filing.getAttribute("target")).toBe("_blank");
    expect(screen.getByRole("link", { name: "All facts" }).getAttribute("href")).toBe("#/companies/c-lin/facts");
    expect(screen.getByText("Showing 1 of 12.")).toBeTruthy();
    expect(screen.getByText("IE000S9YS762")).toBeTruthy();
    expect(screen.queryByText("LIN-OWN")).toBeNull();
    expect(screen.queryByText("LIN-UNIV")).toBeNull();
  });

  it("a Filing link only for http(s) URLs; a parent is linked", async () => {
    head = { ...HEAD, latest_filing: { ...FILING, source_url: "javascript:alert(1)" }, parent: { id: "c-grp", name: "Linde Group" }, revenue: null, capex: null, rnd: null, capex_pct: null, rnd_pct: null };
    renderAt("/companies/c-lin");
    await screen.findByRole("heading", { name: "Linde plc" });
    expect(screen.queryByRole("link", { name: "Filing ↗" })).toBeNull();
    expect(screen.getByRole("link", { name: "Linde Group" }).getAttribute("href")).toBe("#/companies/c-grp");
  });

  it("AC-109: clicking the revenue figure opens the fact trail naming STRATA SEC XBRL", async () => {
    renderAt("/companies/c-lin");
    await screen.findByRole("heading", { name: "Linde plc" });
    fireEvent.click(screen.getByRole("button", { name: "34,000 USD m" }));
    const panel = await screen.findByRole("complementary");
    expect(await within(panel).findByText(/STRATA SEC XBRL/)).toBeTruthy();
    expect(within(panel).getByRole("heading", { level: 2 }).textContent).toBe(TRAIL.field_id);
    fireEvent.click(within(panel).getByRole("button", { name: "Linde 10-K, p. 4" }));
    fireEvent.click(within(panel).getByRole("button", { name: "Close source" }));
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("a head figure without a same-year trends fact says so", async () => {
    head = { ...HEAD, rnd: money(147, 2019) };
    renderAt("/companies/c-lin");
    await screen.findByRole("heading", { name: "Linde plc" });
    fireEvent.click(screen.getByRole("button", { name: "147 USD m" }));
    expect((await screen.findByRole("alert")).textContent).toContain("no fact trail");
  });

  it("a head figure whose Trends lookup fails shows the error", async () => {
    const ok = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn().mockImplementation((i: RequestInfo | URL) =>
      urlOf(i).includes("tab=trends") ? Promise.resolve(json({ detail: "trends down" }, 500)) : (ok as typeof fetch)(i)));
    renderAt("/companies/c-lin");
    await screen.findByRole("heading", { name: "Linde plc" });
    fireEvent.click(screen.getByRole("button", { name: "34,000 USD m" }));
    expect((await screen.findByRole("alert")).textContent).toContain("trends down");
  });

  it("a citation opens the stored URL, the stored file in the viewer, or says there is none", async () => {
    const cite = TRAIL.versions[0].citations[0];
    const original = { ...cite };
    renderAt("/companies/c-lin?tab=trends");
    let loads = 0;
    const openTrail = async () => {
      fireEvent.click((await screen.findAllByRole("button", { name: "34,000 USD m" }))[0]);
      loads += 1;
      await waitFor(() => expect(calls.filter((c) => c.includes("/trail")).length).toBe(loads));
      fireEvent.click(await screen.findByRole("button", { name: "Linde 10-K, p. 4" }));
    };
    await openTrail();
    expect(window.open).toHaveBeenCalledWith("https://sec.example/lin", "_blank", "noopener");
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

  it("the tab is kept in the URL and switching loads that tab", async () => {
    renderAt("/companies/c-lin");
    fireEvent.click(await screen.findByRole("tab", { name: "Trends" }));
    expect(await screen.findByText(/Revenue CAGR/)).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/companies/c-lin?tab=trends");
    expect(screen.getByRole("columnheader", { name: "FY2025" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Trends" }).getAttribute("aria-selected")).toBe("true");
  });

  it("AC-110: the NACE row carries a mapped label, the GICS row none", async () => {
    renderAt("/companies/c-lin?tab=activities");
    const nace = (await screen.findByText("20.11")).closest("tr")!;
    expect(nace.textContent).toContain("mapped");
    expect(screen.getByText("151010").closest("tr")!.querySelector(".ledger-mark")).toBeNull();
    expect(screen.getByRole("link", { name: "theme_1" }).getAttribute("href")).toBe("#/theme/theme_1");
  });

  it("AC-51/53: Theme exposures sits above Theme runs, with share, evidence, activity and run links", async () => {
    renderAt("/companies/c-lin?tab=activities");
    const heading = await screen.findByRole("heading", { name: "Theme exposures" });
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings.indexOf("Theme exposures")).toBeLessThan(headings.indexOf("Theme runs"));
    const rows = within(heading.parentElement!).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([
      ["tax_e v1", "Stack manufacturing", "include", "34 %", "reported", "2 sources", "theme_9"],
      ["tax_e v1", "Stack service", "uncertain", "20–45 %", "modelled", "1 source", "theme_9"],
      ["tax_e v1", "Stack resale", "include", "—", "—", "—", "theme_9"],
    ]);
    expect(within(rows[0]).getByRole("link", { name: "Stack manufacturing" }).getAttribute("href")).toBe("#/taxonomy/graph/tax_e/1/n_a1");
    expect(within(rows[0]).getByRole("link", { name: "theme_9" }).getAttribute("href")).toBe("#/theme/theme_9");
  });

  it("AC-54: no Theme exposures section without exposures", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), exposures: [] } };
    renderAt("/companies/c-lin?tab=activities");
    await screen.findByText("20.11");
    expect(screen.queryByRole("heading", { name: "Theme exposures" })).toBeNull();
  });

  it("the activities tab does not say No data yet. when only exposures exist", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), classifications: [], themes: [], tracked_themes: [] } };
    renderAt("/companies/c-lin?tab=activities");
    await screen.findByText("Stack manufacturing");
    expect(screen.queryByText("No data yet.")).toBeNull();
  });

  it("the activities tab lists the drivers after the theme exposures, one row per hit (spec theme-drivers AC-35)", async () => {
    renderAt("/companies/c-lin?tab=activities");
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

  it("no Drivers section without hits, and the empty text stays only when every section is empty (AC-35b)", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), drivers: [] } };
    renderAt("/companies/c-lin?tab=activities");
    await screen.findByText("20.11");
    expect(screen.queryByRole("heading", { name: "Drivers" })).toBeNull();
    cleanup();
    content = { ...EMPTY, activities: { ...(EMPTY.activities as object), drivers: (CONTENT.activities as { drivers: unknown }).drivers } };
    renderAt("/companies/c-lin?tab=activities");
    await screen.findByRole("heading", { name: "Drivers" });
    expect(screen.queryByText("No data yet.")).toBeNull();
  });

  it("the activities tab lists the tracked themes with role, texts, week and linked evidence", async () => {
    renderAt("/companies/c-lin?tab=activities");
    const [electrolysers, solar] = (await screen.findAllByRole("heading", { name: "Tracked themes" }))[0].parentElement!.querySelectorAll(":scope > ul > li");
    expect(electrolysers.textContent).toContain("Electrolysers");
    expect(electrolysers.textContent).toContain("new · no role · also in company search · 1 text · 2026-W49");
    expect(within(electrolysers as HTMLElement).getByRole("link", { name: "Acme news" }).getAttribute("href")).toBe("https://news.example/acme");
    expect(solar.textContent).toContain("rising · supplier · 3 texts · 2026-W49");
    expect(solar.textContent).not.toContain("also in company search");
  });

  it("the activities tab does not say No data yet. when only tracked themes exist", async () => {
    content = { ...CONTENT, activities: { ...(CONTENT.activities as object), classifications: [], themes: [] } };
    renderAt("/companies/c-lin?tab=activities");
    await screen.findByText("Electrolysers");
    expect(screen.queryByText("No data yet.")).toBeNull();
  });

  it("the activities tab says so when no theme is tracked for the company", async () => {
    content = EMPTY;
    renderAt("/companies/c-lin?tab=activities");
    expect(await screen.findByText("No tracked themes yet.")).toBeTruthy();
  });

  it.each([
    ["finances", /Operating income/], ["segments", /Americas/], ["relations", /Supplies/], ["transition", /Green capex share/],
    ["stewardship", /Climate/], ["holdings", /portfolio_msci_world/], ["sources", /Open the Argus ledger/],
  ])("tab %s shows its content", async (tab, text) => {
    renderAt(`/companies/c-lin?tab=${tab}`);
    expect((await screen.findAllByText(text)).length).toBeGreaterThan(0);
  });

  it("relations: outgoing and incoming rows, evidence and not-verified mark; transition: pending_review mark", async () => {
    renderAt("/companies/c-lin?tab=relations");
    expect(await screen.findByText("We supply Air.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Air Liquide" }).getAttribute("href")).toBe("#/companies/c-air");
    expect(screen.getByText("Subsidiary of")).toBeTruthy();
    expect(screen.getByText("not verified")).toBeTruthy();
    cleanup();
    renderAt("/companies/c-lin?tab=transition");
    expect(await screen.findByText("pending review")).toBeTruthy();
  });

  it("sources link the Argus ledger by its key; stewardship and segments show placeholders for gaps", async () => {
    renderAt("/companies/c-lin?tab=sources");
    expect((await screen.findByRole("link", { name: "Open the Argus ledger" })).getAttribute("href")).toBe("#/argus/ledger/LIN");
    cleanup();
    renderAt("/companies/c-lin?tab=segments");
    expect((await screen.findByText("EMEA")).closest("tr")!.textContent).toContain("—");
  });

  it.each(Object.keys(EMPTY))("AC-111: tab %s without data shows No data yet.", async (tab) => {
    content = EMPTY;
    renderAt(`/companies/c-lin?tab=${tab}`);
    expect(await screen.findByText("No data yet.")).toBeTruthy();
  });

  it("an unknown company is reported with a way back", async () => {
    renderAt("/companies/missing");
    expect((await screen.findByRole("alert")).textContent).toContain("Company not found");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Company not found"); // the page keeps its head (legacy-screens-linear)
  });

  it("another error is shown as it came", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "database down" }, 500)));
    renderAt("/companies/c-lin");
    expect((await screen.findByRole("alert")).textContent).toContain("database down");
  });
});

describe("format helpers", () => {
  it("reads units, tabs, urls and relation kinds", () => {
    expect(valueText(null, null)).toBe("—");
    expect(valueText("text", "USD")).toBe("text");
    expect(valueText(1234.567, "USD million")).toBe("1,234.57 USD m");
    expect(valueText(5, null)).toBe("5");
    expect(ledgerTab("trends")).toBe("trends");
    expect(ledgerTab("nope")).toBe("profile");
    expect(ledgerTab(null)).toBe("profile");
    expect(webUrl("HTTP://x.org")).toBe("HTTP://x.org");
    expect(webUrl("ftp://x")).toBeNull();
    expect(webUrl(null)).toBeNull();
    expect(relationText("supplier_of", "out")).toBe("Supplies");
    expect(relationText("new_kind", "in")).toBe("new kind");
  });
});
