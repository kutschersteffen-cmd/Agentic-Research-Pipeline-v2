// @vitest-environment jsdom
// Alerts & Rules, Engagement & alerts and Ask ARP (spec portfolios-workspace, slice 7), on an API that keeps rules and alerts.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactElement } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), POST: vi.fn(), DELETE: vi.fn() }));
const signedIn = vi.hoisted(() => ({ roles: ["holdings_reader"] }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: { listPortfolios: async () => NAMES }, API_BASE: "" }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "u", name: "U", role: "analyst", roles: signedIn.roles }) }));

import { AlertsPage } from "../src/features/data_hub/portfolios/AlertsPage";
import { AnalyticsPage } from "../src/features/data_hub/portfolios/AnalyticsPage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import type { Alert, AlertRule } from "../src/types";
import { never, pressUnanswered } from "./noAnswer";

const STORED = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8"));
const NAMES = [{ portfolio_id: "P1", name: "Fund One", tags: [] }, { portfolio_id: "P2", name: "Fund Two", tags: [] }];
const POSITIONS: Record<string, unknown> = Object.fromEntries(NAMES.map(({ portfolio_id, name }) =>
  [portfolio_id, { portfolio_id, name, legal_entity: null, style: null, as_of: "2026-09-30", simulated: false, positions: STORED.positions[portfolio_id] }]));
const MONITOR = { kpis: { engaged_exposure_pct: 33.333 }, programme_gaps: [{ programme_id: "climate", label: "Climate", assessed_issuers: 2, flagged_issuers: 1, avg_gap_score: 12.34 }] };

const rule = (change: Partial<AlertRule>): AlertRule => ({
  rule_id: "r1", name: "Emissions limit", rule_type: "portfolio_aggregate_threshold", field_id: "financed_emissions_tco2e", comparator: "gt", threshold_value: 10_000,
  portfolio_ids: [], company_ids: [], severity: "medium", enabled: true, created_at: "2026-10-01T00:00:00Z", ...change,
});
const alert = (change: Partial<Alert>): Alert => ({
  alert_id: "a1", rule_id: "r1", category: "threshold_breach", scope_id: "portfolio__P1", portfolio_id: "P1", company_id: null, company_name: null, observed_value: 12_500,
  threshold_value: 10_000, breach_type: "unknown", snapshot_date: "2026-09-30", data_point_values: null, source_flag_id: null, owner: null, status: "open",
  rationale: "Emissions limit: P1 = 12500.0 gt 10000.0", triggered_at: "2026-10-02T00:00:00Z", ...change,
});
const WEIGHT = rule({ rule_id: "r2", name: "Weight limit", rule_type: "concentration_threshold", field_id: null, threshold_value: 0.5 });
const ALPHA = "00000000-0000-0000-0000-000000000001";
const HEAVY = alert({ alert_id: "a2", rule_id: "r2", scope_id: ALPHA, portfolio_id: null, company_id: ALPHA, company_name: "Alpha Power", observed_value: 0.5714, threshold_value: 0.5, breach_type: "holdings_caused" });

let rules: AlertRule[] = [];
let alerts: Alert[] = [];
let answer: { data?: unknown; error?: string } = {};
beforeEach(() => {
  [rules, alerts, answer] = [[], [], {}];
  signedIn.roles = ["holdings_reader"];
  typed.GET.mockImplementation(async (path: string, options?: { params: { query: { portfolio_id: string } } }) => {
    if (path.endsWith("/rules")) return { data: rules };
    if (path.endsWith("/alerts")) return { data: alerts };
    if (path.endsWith("/monitor")) return { data: MONITOR };
    if (path.endsWith("/climate/schema")) return { data: { fields: [{ field_id: "climate_scope1_tco2e", name: "Scope 1 emissions", unit: "tCO2e" }] } };
    if (path.endsWith("/positions")) return { data: POSITIONS[options!.params.query.portfolio_id] };
    return { data: [] };
  });
  typed.POST.mockImplementation(async (path: string, { params, body }: { params: { path: Record<string, string> }; body: Record<string, unknown> } = { params: { path: {} }, body: {} }) => {
    if (path.endsWith("/ask")) return answer;
    if (path.endsWith("/evaluate-now")) { alerts = [alert({})]; return { data: { threshold_alerts_raised: 1, news_alerts_raised: 0 } }; }
    if (path.endsWith("/transition")) alerts = alerts.map((a) => (a.alert_id === params.path.alert_id ? { ...a, status: body.status as Alert["status"] } : a));
    else if (path.endsWith("/clear-alerts")) alerts = alerts.map((a) => (a.rule_id === params.path.rule_id ? { ...a, status: body.status as Alert["status"] } : a));
    else rules = [...rules.filter((r) => r.rule_id !== body.rule_id), rule({ rule_id: "new", ...body })];
    return { data: {} };
  });
  typed.DELETE.mockImplementation(async (_: string, { params }: { params: { path: { rule_id: string } } }) => { rules = rules.filter((r) => r.rule_id !== params.path.rule_id); return { data: undefined }; });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

/** A page with the right panel beside it, as the app shows them. */
function WithPanel({ page }: { page: ReactElement }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{page}<aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
const show = (page: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WithPanel page={page} /></QueryClientProvider>);
const showAlerts = async () => { show(<AlertsPage />); await screen.findByRole("region", { name: "Rules" }); };
const showPortfolio = (view: string, compare: string | null = null) => show(<AnalyticsPage portfolioId="P1" view={view} compare={compare} onSendUniverse={() => {}} />);
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const press = (name: string | RegExp, where = screen as Pick<typeof screen, "getByRole">) => fireEvent.click(where.getByRole("button", { name }));
const type = (label: RegExp, value: string) => fireEvent.change(panel().getByLabelText(label), { target: { value } });
const region = (name: string) => within(screen.getByRole("region", { name }));
const cells = (name: string) => region(name).getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell").map((c) => c.textContent));
const posted = (end: string) => typed.POST.mock.calls.filter(([path]) => path.endsWith(end)).map(([, options]) => options?.body);

describe("rules", () => {
  it("adds a rule, checks it and shows its alert (AC-66)", async () => {
    await showAlerts();
    expect(screen.getByText("No rules yet. A rule raises an alert when a figure crosses its threshold.")).toBeTruthy();
    press("New rule");
    type(/^Name/, "Emissions limit");
    type(/^Raise an alert when/, "emissions");
    type(/^Threshold/, "10000");
    press("Add rule", panel());
    await waitFor(() => expect(cells("Rules")).toEqual([["Emissions limit", "Financed emissions of the portfolio > 10,000 tCO2e", "All portfolios", "Yes", "0", "EditTurn offDelete"]]));
    expect(posted("/rules")).toEqual([{ name: "Emissions limit", rule_type: "portfolio_aggregate_threshold", field_id: "financed_emissions_tco2e", comparator: "gt", threshold_value: 10000, portfolio_ids: [], severity: "medium", enabled: true }]);
    rules = [rule({})];
    press("Check now");
    expect(await screen.findByText("All rules checked against the latest holdings. 1 new alert.")).toBeTruthy();
    await waitFor(() => expect(cells("Alerts")).toEqual([["Fund One", "Fund One", "Emissions limit", "12,500", "10,000", "Open"]]));
    expect(cells("Rules")[0][4]).toBe("1");
  });

  it("stores each choice of the form in its own shape", async () => {
    await showAlerts();
    const stored = async (kind: string, typedValue: string) => {
      press("New rule");
      type(/^Name/, kind);
      type(/^Raise an alert when/, kind);
      type(/^Threshold/, typedValue);
      const before = posted("/rules").length;
      press("Add rule", panel());
      await waitFor(() => expect(posted("/rules").length).toBe(before + 1));
      const { rule_type, field_id, comparator, threshold_value } = posted("/rules").at(-1);
      return [rule_type, field_id, comparator, threshold_value];
    };
    expect(await stored("weight", "7")).toEqual(["concentration_threshold", null, "gt", 0.07]);
    expect(await stored("waci", "80")).toEqual(["portfolio_aggregate_threshold", "climate_carbon_intensity", "gt", 80]);
    expect(await stored("controversy", "4")).toEqual(["field_threshold", "controversy_level", "gte", 4]);
    expect(await stored("esg", "4")).toEqual(["field_threshold", "esg_score", "lt", 4]);
  });

  it("keeps the shape of a rule that the form does not offer (AC-72)", async () => {
    rules = [rule({ rule_type: "field_threshold", field_id: "climate_scope1_tco2e", comparator: "lte", threshold_value: 5, name: "Scope 1" })];
    await showAlerts();
    await waitFor(() => expect(cells("Rules")[0][1]).toBe("Scope 1 emissions ≤ 5 tCO2e"));
    press("Edit", region("Rules"));
    expect(panel().queryByLabelText(/^Raise an alert when/)).toBeNull();
    type(/^Threshold/, "9");
    press("Save rule", panel());
    await waitFor(() => expect(posted("/rules")).toEqual([{ ...rule({ rule_type: "field_threshold", field_id: "climate_scope1_tco2e", comparator: "lte", name: "Scope 1" }), threshold_value: 9 }]));
  });

  it("keeps several portfolios of a rule unless one is chosen", async () => {
    rules = [rule({ portfolio_ids: ["P1", "P2"] })];
    await showAlerts();
    expect(cells("Rules")[0][2]).toBe("Fund One, Fund Two");
    press("Edit", region("Rules"));
    press("Save rule", panel());
    await waitFor(() => expect(posted("/rules").at(-1).portfolio_ids).toEqual(["P1", "P2"]));
    press("Edit", region("Rules"));
    type(/^Applies to/, "P2");
    press("Save rule", panel());
    await waitFor(() => expect(posted("/rules").at(-1).portfolio_ids).toEqual(["P2"]));
  });

  it("names the companies that a rule is limited to", async () => {
    rules = [rule({ company_ids: ["bmw", "sap"] }), rule({ rule_id: "r3", portfolio_ids: ["P1"], company_ids: ["bmw"] })];
    await showAlerts();
    expect(cells("Rules").map((row) => row[2])).toEqual(["bmw, sap", "Fund One, bmw"]);
  });

  it("turns a rule off and on (AC-93)", async () => {
    rules = [rule({})];
    await showAlerts();
    press("Turn off");
    expect(await screen.findByRole("button", { name: "Turn on" })).toBeTruthy();
    expect(posted("/rules")).toEqual([rule({ enabled: false })]);
  });

  it("clears the live alerts of a rule before it can be deleted (AC-70)", async () => {
    [rules, alerts] = [[rule({})], [alert({ status: "acknowledged" })]];
    await showAlerts();
    press("Delete");
    expect(panel().getByText("This rule has 1 live alerts. Clear them first.")).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Delete" })).toBeNull();
    type(/^Reason/, " Checked ");
    press("Clear alerts", panel());
    const remove = await panel().findByRole("button", { name: "Delete" });
    expect(document.activeElement).toBe(remove); // the form is gone, the keyboard goes on from here
    fireEvent.click(remove);
    expect(await screen.findByText("No rules yet. A rule raises an alert when a figure crosses its threshold.")).toBeTruthy();
    expect(posted("/clear-alerts")).toEqual([{ status: "resolved", reason: "Checked" }]);
    expect(document.activeElement?.textContent).toBe("Rules");
    press("Resolved 1");
    expect(cells("Alerts")).toEqual([["Fund One", "Fund One", "Deleted rule", "12,500", "10,000", "Resolved"]]);
  });

  it("locks the rules on holdings without holdings access and hides their figures (AC-95)", async () => {
    signedIn.roles = [];
    [rules, alerts] = [[WEIGHT, rule({ rule_type: "field_threshold", field_id: "esg_score", comparator: "lt", threshold_value: 4, name: "Low ESG" })], [{ ...HEAVY, observed_value: null, rationale: "Needs holdings access." }]];
    await showAlerts();
    expect(cells("Alerts")).toEqual([["Alpha Power", "All portfolios", "Weight limit", "–", "50%", "Open"]]);
    const usable = region("Rules").getAllByRole("button", { name: "Delete" }).map((b) => !(b as HTMLButtonElement).disabled);
    expect(usable).toEqual([false, true]);
    press("Alpha Power");
    expect(panel().getByText("Needs holdings access.")).toBeTruthy();
    press("New rule");
    expect(panel().getAllByRole("option").map((o) => o.textContent)).toEqual(["the controversy level of a company is at least", "the ESG score of a company is below", "All portfolios"]);
  });
});

describe("alerts", () => {
  it("records a decision and counts it (AC-67, AC-94)", async () => {
    [rules, alerts] = [[rule({})], [alert({})]];
    await showAlerts();
    press("Fund One");
    press("Acknowledge", panel());
    expect(await screen.findByRole("button", { name: "Acknowledged 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open 0" })).toBeTruthy();
    expect(screen.getByText("No alerts.")).toBeTruthy();
    press("False positive", panel());
    expect(await screen.findByRole("button", { name: "False positive 1" })).toBeTruthy();
  });

  it("says whether the holdings or the data caused the alert", async () => {
    [rules, alerts] = [[WEIGHT], [HEAVY]];
    await showAlerts();
    press("Alpha Power");
    expect(panel().getByText("Cause").nextElementSibling!.textContent).toBe("Holdings-caused");
  });

  it("draws the alerts by portfolio, rule or status (AC-68, AC-97)", async () => {
    [rules, alerts] = [[WEIGHT], [HEAVY]];
    await showAlerts();
    expect(cells("Alerts")).toEqual([["Alpha Power", "All portfolios", "Weight limit", "57.1%", "50%", "Open"]]);
    press("Chart", region("Alerts"));
    expect([...document.querySelectorAll(".wg-chart text")].map((t) => t.textContent)).toEqual(["All portfolios", "1"]);
    press("Edit", region("Alerts"));
    type(/^What to show/, "rule");
    expect(screen.getByText("Alerts by rule")).toBeTruthy();
    press("100 % stacked", panel());
    type(/^Split by/, "status");
    expect(screen.getByText("Alerts by rule and status")).toBeTruthy();
  });

  it("names a news event and a simulated value for what they are", async () => {
    alerts = [
      alert({ alert_id: "n", rule_id: null, category: "news_controversy", portfolio_id: null, scope_id: "beta", company_id: "beta", company_name: "Beta Steel", observed_value: null, threshold_value: null, rationale: "Fined for a spill." }),
      alert({ alert_id: "s", rationale: "Emissions limit: P1 = 1 gt 0 Simulated: the figure uses simulated ESG data, not real data." }),
    ];
    await showAlerts();
    expect(cells("Alerts")[0]).toEqual(["Beta Steel", "All portfolios", "News controversy", "–", "–", "Open"]);
    press("Beta Steel");
    expect(panel().getByText("Fined for a spill.")).toBeTruthy();
    press("Fund One");
    expect(panel().getByText("Simulated: the figure uses simulated ESG data, not real data.")).toBeTruthy();
  });

  it("says when the alerts cannot be loaded and tries again", async () => {
    typed.GET.mockResolvedValue({ error: "500: down" });
    show(<AlertsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The alerts could not be loaded: down.Try again");
  });
});

describe("Engagement & alerts", () => {
  const figures = () => [...document.querySelectorAll(".key-figures")].at(-1)!.textContent;

  it("lists the alerts that concern the portfolio, with the engaged exposure and the gaps (AC-71, AC-96)", async () => {
    [rules, alerts] = [
      [rule({}), WEIGHT, { ...WEIGHT, rule_id: "r3", portfolio_ids: ["P2"] }],
      [alert({}), alert({ alert_id: "b", portfolio_id: "P2", scope_id: "portfolio__P2" }), HEAVY, { ...HEAVY, alert_id: "c", rule_id: "r3" }, { ...HEAVY, alert_id: "d", company_id: "elsewhere" }],
    ];
    showPortfolio("engagement");
    await screen.findByRole("region", { name: "Alerts" });
    expect(cells("Alerts").map((row) => [row[0], row[2]])).toEqual([["Fund One", "Emissions limit"], ["Alpha Power", "Weight limit"]]);
    expect(figures()).toBe("Engaged exposure33.3%Alerts2Open2");
    expect(cells("Programme gaps")).toEqual([["Climate", "2", "1", "12.3"]]);
    press("Alpha Power");
    expect(panel().getByText("Weight of one company > 50%")).toBeTruthy();
  });

  it("shows both portfolios of a comparison", async () => {
    [rules, alerts] = [[rule({})], [alert({}), alert({ alert_id: "b", portfolio_id: "P2", scope_id: "portfolio__P2", status: "resolved" })]];
    showPortfolio("engagement", "P2");
    await screen.findByRole("region", { name: "Programme gaps of Fund Two" });
    expect(figures()).toBe("Engaged exposure33.3%33.3%Alerts11Open10");
    expect(cells("Alerts").map((row) => row[0])).toEqual(["Fund One", "Fund Two"]);
  });
});

describe("Ask ARP", () => {
  const ask = async () => {
    showPortfolio("overview");
    await screen.findAllByRole("region");
    press("Ask ARP");
    type(/^Question/, "x");
    press("Ask", panel());
  };

  const result = { spec_name: "x", group_by: "company_name", metric: "market_value_sum", as_of: "2026-11-12", total_market_value_eur: 1.5e8, unresolved_market_value_eur: 0,
    rows: [{ group_value: "Beta Steel", market_value_eur: 5e7, holding_count: 1 }, { group_value: "Alpha Power", market_value_eur: 1e8, holding_count: 1 }] };
  const spec = { portfolio_filter: ["P1"], security_filter: { asset_class: "Equity" }, data_point_field_id: null, metric: "market_value_sum" };
  const answered = (change: { spec?: object; result?: object }) => ({ data: { question: "x", resolvable: true, answer_text: "Total: EUR 150,000,000 (portfolios=['P1'])", clarification_needed: "",
    snapshot_dates: ["2026-09-30"], trend: null, spec: { ...spec, ...change.spec }, result: { ...result, ...change.result } } });
  const tableOf = () => panel().getAllByRole("row").map((row) => [...row.children].map((c) => c.textContent));

  it("asks about the open portfolio and answers in one sentence and a table, the largest first (AC-73)", async () => {
    answer = answered({});
    await ask();
    expect(await panel().findByText("Fund One holds EUR 150.0m in Equity, 93.8% of the portfolio, in 2 companies.")).toBeTruthy();
    expect(posted("/ask")).toEqual([{ question: "x", portfolio_ids: ["P1"] }]);
    expect(panel().getByText("Context: Fund One, holdings as of 2026-09-30")).toBeTruthy();
    expect(tableOf()).toEqual([["Company", "Market value (EUR)", "Weight"], ["Alpha Power", "100,000,000", "62.50%"], ["Beta Steel", "50,000,000", "31.25%"]]);
    expect(panel().queryByText(/portfolios=/)).toBeNull();
  });

  it("names the portfolios of the answer, and calls lines of holdings positions", async () => {
    const byPortfolio = { group_by: "portfolio_id", metric: "count", rows: [{ group_value: "P1", holding_count: 3 }, { group_value: "P2", holding_count: 5 }] };
    answer = answered({ spec: { portfolio_filter: [], security_filter: {}, metric: "count" }, result: byPortfolio });
    await ask();
    expect(await panel().findByText("All portfolios have 8 positions. One company can have several.")).toBeTruthy();
    expect(tableOf()).toEqual([["Portfolio", "Positions"], ["Fund Two", "5"], ["Fund One", "3"]]);
  });

  it("gives no weight for another portfolio that the question names", async () => {
    answer = answered({ spec: { portfolio_filter: ["P2"], security_filter: {} } });
    await ask();
    expect(await panel().findByText("Fund Two holds EUR 150.0m, in 2 companies.")).toBeTruthy();
    expect(tableOf()[0]).toEqual(["Company", "Market value (EUR)"]);
  });

  it("answers with averages and says what has no value", async () => {
    answer = answered({ spec: { data_point_field_id: "scope_1", security_filter: {}, metric: "weighted_avg_datapoint" }, result: { group_by: "sector", metric: "weighted_avg_datapoint", unresolved_market_value_eur: 198_360,
      rows: [{ group_value: "Unknown", weighted_avg_value: null, coverage_pct: null, holding_count: 1 }, { group_value: "Utilities", weighted_avg_value: 12.345, coverage_pct: 1, holding_count: 1 }] } });
    await ask();
    expect(await panel().findByText("Average Scope 1 by sector, weighted by market value: Fund One. Holdings of EUR 198,360 have no value and are left out.")).toBeTruthy();
    expect(tableOf().slice(1)).toEqual([["Utilities", "12.35", "100.0%"], ["Unknown", "–", "–"]]);
  });

  it("keeps the question when there is no answer (AC-74)", async () => {
    answer = { error: "502: upstream" };
    await ask();
    expect((await panel().findByRole("alert")).textContent).toBe("Ask could not answer this question. Try again.");
    expect((panel().getByLabelText(/^Question/) as HTMLTextAreaElement).value).toBe("x");
  });
});

it("says after 30 s that clearing the alerts of a rule got no answer, and keeps the reason (spec recheck-findings, AC-13)", async () => {
  [rules, alerts] = [[rule({})], [alert({ status: "acknowledged" })]];
  await showAlerts();
  press("Delete");
  type(/^Reason/, "Checked");
  typed.POST.mockImplementation(never);
  await pressUnanswered(() => panel().getByRole("button", { name: "Clear alerts" }));
  expect((panel().getByLabelText(/^Reason/) as HTMLInputElement).value).toBe("Checked");
});
