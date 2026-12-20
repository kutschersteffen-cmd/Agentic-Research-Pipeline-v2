// Design Studio Rules (spec design-studio-redesign, slice 5): the Rules page, its side panel and the builder's Rules
// step against an in-memory stand-in for the screen-rules and alert-rules endpoints.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { BLANK_FIELDS } from "../src/lib/frameworks";
import { RulesStep } from "../src/pages/transition/frameworks/RulesStep";
import { screenCondition, type ScreenRule } from "../src/lib/screenRules";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const screenRule = (over: Partial<ScreenRule> = {}): ScreenRule => ({
  rule_id: "srule_000000000001", name: "Large holdings", metric_id: "market_value_eur", comparator: "gt", threshold: 40000000,
  status: "draft", author: "analyst1", created_at: "2026-12-13T08:00:00.000000+00:00", ratified_by: null, ratified_at: null, ...over,
});
const ALERT = { rule_id: "rule_1", name: "WACI watch", rule_type: "field_threshold", field_id: "waci", company_ids: [], portfolio_ids: [], comparator: "gte", threshold_value: 150, severity: "medium", enabled: true, created_at: "2026-12-01T00:00:00+00:00" };

let role = "analyst";
let userId = "analyst1";
let rules: ScreenRule[];
const calls: string[] = [];
const sent: Record<string, any> = {};

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  userId = "analyst1";
  rules = [screenRule()];
  calls.length = 0;
  for (const k of Object.keys(sent)) delete sent[k];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    const body = text ? JSON.parse(text) : null;
    calls.push(`${method} ${u}`);
    if (u.includes("/api/me")) return json({ user_id: userId, name: userId, role });
    if (u.endsWith("/screen-rules") && method === "GET") return json({ rules });
    if (u.endsWith("/screen-rules") && method === "POST") {
      sent.create = body;
      if (body.name === "Taken") return json({ detail: "A screen rule with this name exists." }, 409);
      const made = screenRule({ ...body, rule_id: "srule_00000000abcd", author: userId });
      rules.unshift(made);
      return json(made, 201);
    }
    const one = u.match(/screen-rules\/(srule_\w+)(\/ratify)?$/);
    if (one) {
      const rule = rules.find((r) => r.rule_id === one[1])!;
      if (method === "DELETE") { rules = rules.filter((r) => r !== rule); return new Response(null, { status: 204 }); }
      Object.assign(rule, { status: "ratified", ratified_by: userId, ratified_at: "2026-12-13T09:00:00.000000+00:00" });
      return json(rule);
    }
    if (u.endsWith("/api/portfolio/monitoring/rules")) return json([ALERT]);
    if (u.endsWith("/api/semantic/metrics")) return json([{ field_id: "market_value_eur", name: "Market value", retired: false, domain: "holdings" }, { field_id: "waci", name: "WACI", retired: false, domain: "climate" }, { field_id: "old", name: "Old", retired: true, domain: null }]);
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const rowOf = async (name: string) => (await screen.findByRole("button", { name })).closest("tr")!;

describe("Rules page", () => {
  it("lists alert rules first, then screen rules, with counts on the kind tabs", async () => {
    renderAt("/transition/rules");
    expect(await screen.findByRole("heading", { level: 1, name: "Rules" })).toBeTruthy();
    const alert = await rowOf("WACI watch");
    expect(within(alert).getByText("Alert")).toBeTruthy();
    expect(within(alert).getByText("waci ≥ 150")).toBeTruthy();
    expect(within(alert).getByText("Enabled")).toBeTruthy();
    const draft = await rowOf("Large holdings");
    expect(within(draft).getByText("Market value > 40000000")).toBeTruthy();
    expect(within(draft).getByText("Draft")).toBeTruthy();
    expect(screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")?.textContent)).toEqual(["WACI watch", "Large holdings"]);
    expect(screen.getByRole("button", { name: "All 2" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Screens 1" }));
    expect(screen.queryByRole("button", { name: "WACI watch" })).toBeNull();
    expect(screen.getByRole("button", { name: "Screens 1" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Alerts 1" }));
    expect(screen.queryByRole("button", { name: "Large holdings" })).toBeNull();
  });

  it("saves a new screen rule and shows it as a draft", async () => {
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "New screen rule" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Big" } });
    fireEvent.change(screen.getByLabelText("Measure"), { target: { value: "waci" } });
    fireEvent.change(screen.getByLabelText("Comparator"), { target: { value: "lte" } });
    fireEvent.change(screen.getByLabelText("Threshold"), { target: { value: "12.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const row = await rowOf("Big");
    expect(sent.create).toEqual({ name: "Big", metric_id: "waci", comparator: "lte", threshold: 12.5 });
    expect(within(row).getByText("WACI ≤ 12.5")).toBeTruthy();
  });

  it("refuses an empty threshold instead of saving 0", async () => {
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "New screen rule" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Empty" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Enter a number for the threshold.");
    expect(sent.create).toBeUndefined();
  });

  it("shows the server's refusal and keeps the form", async () => {
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "New screen rule" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Taken" } });
    fireEvent.change(screen.getByLabelText("Threshold"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toContain("A screen rule with this name exists.");
    expect(screen.getByLabelText("Name")).toBeTruthy();
  });

  it("lets only a second approver ratify, and the author or an analyst delete a draft", async () => {
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "Large holdings" }));
    const panel = within(await screen.findByRole("complementary", { name: "Context" }));
    expect(panel.getByRole("heading", { level: 2, name: "Large holdings" })).toBeTruthy();
    expect(panel.getByText("Screen rule")).toBeTruthy();
    expect(panel.getByText("Author analyst1")).toBeTruthy();
    expect(panel.queryByRole("button", { name: "Ratify" })).toBeNull();
    fireEvent.click(panel.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Large holdings" })).toBeNull());
    expect(calls).toContain("DELETE /api/design-studio/screen-rules/srule_000000000001");
    expect(within(screen.getByRole("complementary", { name: "Context" })).queryByRole("tab", { name: "Checks" })).toBeNull();
  });

  it("hides Ratify from the author even as an approver, and ratifies as another approver", async () => {
    role = "approver";
    userId = "analyst1";
    const mine = renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "Large holdings" }));
    expect(within(await screen.findByRole("complementary", { name: "Context" })).queryByRole("button", { name: "Ratify" })).toBeNull();
    mine.unmount();
    userId = "approver1";
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "Large holdings" }));
    fireEvent.click(within(await screen.findByRole("complementary", { name: "Context" })).getByRole("button", { name: "Ratify" }));
    expect(await screen.findByText("Ratified by approver1")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Large holdings" })).toBeTruthy(); // the rule stays open
    expect(screen.queryByRole("button", { name: "Ratify" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
    expect(within(await rowOf("Large holdings")).getByText("Ratified")).toBeTruthy();
  });

  it("links an alert rule to Alerts and offers a viewer no way to write", async () => {
    role = "viewer";
    renderAt("/transition/rules");
    expect(screen.queryByRole("button", { name: "New screen rule" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "WACI watch" }));
    expect(within(await screen.findByRole("complementary", { name: "Context" })).getByRole("link", { name: "Edit in Alerts" }).getAttribute("href")).toBe("#/portfolio-monitoring/monitoring");
    expect(screen.getByText("Alert rule")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("opens in the Checks tab, keeps the table's own row selected, and clears on Close rule and Escape", async () => {
    renderAt("/transition/rules");
    const row = await rowOf("Large holdings");
    fireEvent.click(within(row).getByRole("button", { name: "Large holdings" }));
    const panel = within(await screen.findByRole("complementary", { name: "Context" }));
    expect(panel.getByRole("tab", { name: "Checks" }).getAttribute("aria-selected")).toBe("true");
    expect(row.getAttribute("aria-selected")).toBe("true");
    expect(document.querySelector(".rules-panel")).toBeNull();
    fireEvent.click(panel.getByRole("button", { name: "Close rule" }));
    expect(row.getAttribute("aria-selected")).toBe("false");
    expect(panel.queryByRole("tab", { name: "Checks" })).toBeNull();
    fireEvent.click(within(row).getByRole("button", { name: "Large holdings" }));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(row.getAttribute("aria-selected")).toBe("false");
  });

  it("shows a refused ratify in the Checks tab and keeps the rule open", async () => {
    role = "approver";
    userId = "approver1";
    const fetchMock = vi.mocked(fetch);
    const inner = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (input, init) => {
      const u = urlOf(input);
      if (u.endsWith("/ratify")) return json({ detail: "Rule already ratified." }, 409);
      return inner(input, init);
    });
    renderAt("/transition/rules");
    fireEvent.click(await screen.findByRole("button", { name: "Large holdings" }));
    const panel = within(await screen.findByRole("complementary", { name: "Context" }));
    fireEvent.click(panel.getByRole("button", { name: "Ratify" }));
    expect((await panel.findByRole("alert")).textContent).toContain("Rule already ratified.");
    expect(panel.getByRole("button", { name: "Ratify" })).toBeTruthy();
  });
});

describe("screenCondition", () => {
  it("names the metric and prints the threshold as a plain number", () => {
    expect(screenCondition(screenRule(), { market_value_eur: "Market value" })).toBe("Market value > 40000000");
    expect(screenCondition(screenRule({ metric_id: "x", comparator: "lte", threshold: 0.5 }), {})).toBe("x ≤ 0.5");
  });
});

describe("Framework builder, Rules step", () => {
  const withClient = (ui: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}>{ui}</QueryClientProvider>);

  it("toggles a screen rule by its name and reports the new list", async () => {
    rules = [screenRule({ status: "ratified" }), screenRule({ rule_id: "srule_000000000002", name: "Small" })];
    const set = vi.fn();
    withClient(<RulesStep fields={{ ...BLANK_FIELDS, rule_ids: ["srule_000000000002"] }} set={set} locked={false} />);
    const large = await screen.findByRole("button", { name: "Large holdings" }); // ratified: no Draft marker
    expect(large.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("button", { name: "Small Draft" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(large);
    expect(set).toHaveBeenCalledWith({ rule_ids: ["srule_000000000002", "srule_000000000001"] });
    fireEvent.click(screen.getByRole("button", { name: "Small Draft" }));
    expect(set).toHaveBeenLastCalledWith({ rule_ids: [] });
  });

  it("disables the chips of a version nobody may edit", async () => {
    withClient(<RulesStep fields={BLANK_FIELDS} set={vi.fn()} locked />);
    expect(((await screen.findByRole("button", { name: "Large holdings Draft" })) as HTMLButtonElement).disabled).toBe(true);
  });
});
