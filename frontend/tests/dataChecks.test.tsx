// @vitest-environment jsdom
// The Data Checks screen (spec data-checks, slice 2): its rule table, the panel of a value and the open point on the Overview.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { useState, type ReactElement } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
const signedIn = vi.hoisted(() => ({ me: {} as Record<string, unknown> }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: {}, API_BASE: "", downloadFile: vi.fn() }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => signedIn.me }));

import { ChecksPage, DataHubOverview } from "../src/features/data_hub";
import { sinceOf } from "../src/features/data_hub/checks/text";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

type Row = Record<string, unknown>;
const RULES = [
  ["company_has_official_id", "Companies have a number", "companies", "gap"],
  ["company_has_sector", "Companies have a sector", "companies", "gap"],
  ["fact_has_source", "Values name their source", "values", "error"],
  ["fact_unit_plain", "Units are plain", "values", "error"],
  ["field_has_definition", "Fields are defined", "fields", "error"],
  ["link_ends_exist", "Links lead somewhere", "links", "error"],
] as const;
const rule = (i: number, change: Row = {}) => ({ id: RULES[i][0], title: RULES[i][1], counted: RULES[i][2], level: RULES[i][3], why: "Because.", of: 10, count: null, before: null, ...change });
const state = (change: Row = {}) => ({ checking: null, failed: false, errors: 0, last: null, model: { kinds: 23, relations: 36, rules: 6 }, rules: RULES.map((_, i) => rule(i)), ...change });
const value = (key: string, change: Row = {}) => ({ key, name: "Heidelberg", company_id: "c1", field: "capex", period_end: "2025-12-31", value: "264.5", unit: "in €m", status: "approved", run_id: null, run_type: null, doc_id: null, document: null, page: null, quote: null, ...change });

let checks: Row;
let rulePage: Row;
beforeEach(() => {
  signedIn.me = { user_id: "u", name: "U", role: "analyst", roles: ["holdings_reader"] };
  checks = state();
  rulePage = { rule: rule(2, { count: 2 }), total: 2, hits: [], accepted: [] };
  typed.GET.mockImplementation(async (path: string) => {
    if (path === "/api/data-hub/checks") return { data: checks };
    if (path === "/api/data-hub/checks/{rule_id}") return { data: rulePage };
    if (path.endsWith("/state")) return { data: { in_use: { state_id: "s1", name: "State", as_of: "2026-10-31", status: "in_use", released_by: "A", released_at: "2026-11-05T09:00:00" }, new: null, waiting: null, accepted: [], coming_up: [], points: [], feeds: [], steps: {} } };
    throw new Error(`unexpected ${path}`);
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function WithPanel({ page }: { page: ReactElement }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{page}<aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
const show = (page: ReactElement) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><WithPanel page={page} /></MemoryRouter></QueryClientProvider>);
const rows = async () => within(await screen.findByRole("table", { name: /Must always hold/ })).getAllByRole("row").slice(1);

describe("Data Checks", () => {
  it("says Not checked yet before the first check (AC-51)", async () => {
    show(<ChecksPage params={[]} />);
    await screen.findByRole("heading", { level: 2, name: "Not checked yet" });
    const results = (await rows()).map((r) => within(r).getAllByRole("cell")[2].textContent);
    expect(results).toEqual(["Not checked yet", "Not checked yet", "Not checked yet", "Not checked yet"]);
  });

  it("compares a count with the check before (AC-63)", () => {
    expect([null, 3, 5, 2].map((before) => sinceOf({ count: 3, before }))).toEqual(["First check", "No change", "2 fewer", "1 more"]);
  });

  it("says that the last check did not finish (AC-64)", async () => {
    checks = state({ failed: true, last: { at: "2026-12-30T02:00:00", took_s: 4 }, errors: 1, rules: RULES.map((_, i) => rule(i, { count: i === 2 ? 1 : 0 })) });
    show(<ChecksPage params={[]} />);
    expect(await screen.findByText("The last check did not finish. The results below are from the one before.")).toBeTruthy();
  });

  it("links a value to its theme run or its extraction run (AC-65)", async () => {
    rulePage = { ...rulePage, hits: [value("f1", { run_id: "th_1", run_type: "theme" }), value("f2", { field: "scope1", run_id: "ex_2", run_type: "extraction" })] };
    show(<ChecksPage params={["fact_has_source"]} />);
    expect(await screen.findByRole("searchbox", { name: "Search values" })).toBeTruthy(); // a search stands on every rule page, also for two rows (AC-60)
    fireEvent.click(await screen.findByRole("button", { name: "Heidelberg", hidden: false }).catch(async () => (await screen.findAllByRole("button", { name: "Heidelberg" }))[0]));
    const panel = within(screen.getByRole("complementary", { name: "Panel" }));
    expect((await panel.findByRole("link", { name: "Open in the theme run" })).getAttribute("href")).toBe("#/theme/th_1");
    fireEvent.click(screen.getAllByRole("button", { name: "Heidelberg" })[1]);
    expect((await panel.findByRole("link", { name: "Correct in Review" })).getAttribute("href")).toBe("#/argus/review/ex_2");
  });

  it("shows the original a value was read from", async () => {
    const hit = value("f1", { doc_id: "d 1", document: "Annual report 2025", page: 4, quote: "Capex was 264.5 million." });
    rulePage = { ...rulePage, hits: [hit, value("f2")] };
    show(<ChecksPage params={["fact_has_source"]} />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Heidelberg" }))[0]);
    const panel = within(screen.getByRole("complementary", { name: "Panel" }));
    expect(panel.getByRole("button", { name: "Original" }).getAttribute("aria-pressed")).toBe("true");
    expect(typed.GET).toHaveBeenCalledWith("/api/originals/{kind}/{ref}/place", { params: { path: { kind: "library", ref: btoa("d 1").replace(/=+$/, "") }, query: { q: hit.quote, page: 4 } } });
    fireEvent.click(panel.getByRole("button", { name: "Passage" }));
    expect(panel.getByText("“Capex was 264.5 million.”")).toBeTruthy();
  });

  it("puts the broken entries into the Open points when nothing else is open (AC-66)", async () => {
    checks = state({ errors: 2, last: { at: "2026-12-30T02:00:00", took_s: 4 }, rules: RULES.map((_, i) => rule(i, { count: i === 2 ? 2 : 0 })) });
    show(<DataHubOverview />);
    await screen.findByRole("heading", { level: 2, name: "2 entries break a rule" });
    const points = within(await screen.findByRole("region", { name: "Open points" }));
    expect(points.getAllByRole("row")).toHaveLength(2);
    expect(points.getByText("Data Checks")).toBeTruthy();
    expect(points.getByRole("link", { name: /Look/ }).getAttribute("href")).toBe("#/checks");
  });
});
