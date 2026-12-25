// Spec new-screens slice 8 (AC-41): Background agents is a page of Agent ARP. Its entry stands in the pane, is marked while the page is open,
// and the page holds the two agents, one card each, with a switch and a schedule.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    if (path.endsWith("/schedule")) return json({ enabled: path.includes("calibration"), interval_hours: 24, taxonomy_ids: null });
    if (path === "/api/taxonomies") return json({ taxonomies: [] });
    if (path === "/api/runs") return json({ runs: [] });
    return json([]);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("the pane has the entry Background agents, marked on the page, which holds both agents with a switch and a schedule", async () => {
  render(<AgentScreen search="?mode=agents" />);
  const entry = await screen.findByRole("link", { name: "Background agents" });
  expect(entry.getAttribute("aria-current")).toBe("page");
  for (const [name, on] of [["Taxonomy Researcher", false], ["Calibration Agent", true]] as const) {
    const card = within(await screen.findByRole("region", { name }));
    expect((await card.findByRole("switch", { name: "Runs by itself" })).getAttribute("aria-checked")).toBe(String(on));
    expect(card.getByRole("combobox", { name: "How often" }).textContent).toBe("Every day");
  }
  expect(screen.queryByRole("textbox", { name: /ask/i })).toBeNull(); // no chat box on this page
});

it("the entry is not marked on another page of Agent ARP", async () => {
  render(<AgentScreen />);
  expect((await screen.findByRole("link", { name: "Background agents" })).getAttribute("aria-current")).toBeNull();
});

it("a stored interval that is not in the list stands in it, and the switch of each card can be turned on", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    if (path.endsWith("/schedule")) return json({ enabled: false, interval_hours: 5, taxonomy_ids: null });
    if (path === "/api/taxonomies") return json({ taxonomies: [] });
    if (path === "/api/runs") return json({ runs: [] });
    return json([]);
  }));
  render(<AgentScreen search="?mode=agents" />);
  for (const name of ["Taxonomy Researcher", "Calibration Agent"]) {
    const card = within(await screen.findByRole("region", { name }));
    const how = await card.findByRole("combobox", { name: "How often" });
    expect(how.textContent).toBe("Every 5 hours");
    const sw = card.getByRole("switch", { name: "Runs by itself" });
    fireEvent.click(sw);
    expect(sw.getAttribute("aria-checked")).toBe("true");
  }
});

it("the head of a card says On or Off, the scans of both agents stand in one list below, and a scan button is a quiet one", async () => {
  const run = (run_id: string, created_at: string, review_count: number) => ({ run_id, status: "completed", company_count: 4, completed_count: 4, failed_count: 0, review_count, created_at });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "http://x");
    if (url.pathname.endsWith("/schedule")) return json({ enabled: url.pathname.includes("calibration"), interval_hours: 24, taxonomy_ids: null });
    if (url.pathname === "/api/taxonomies") return json({ taxonomies: [] });
    if (url.pathname === "/api/runs") return json({ runs: url.searchParams.get("run_type") === "calibration" ? [run("calibration_1", "2026-12-24T10:00:00Z", 1)] : [run("taxonomy_1", "2026-12-23T10:00:00Z", 3)] });
    return json([]);
  }));
  render(<AgentScreen search="?mode=agents" />);
  const head = async (name: string) => (await within(await screen.findByRole("region", { name })).findByText(/^(On|Off)$/)).textContent;
  expect(await head("Calibration Agent")).toBe("On");
  expect(await head("Taxonomy Researcher")).toBe("Off");
  const past = within(await screen.findByRole("region", { name: "Past scans" }));
  const rows = (await past.findAllByRole("row")).slice(1).map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent));
  expect(rows.map((r) => [r[0], r[3]])).toEqual([["Calibration Agent", "1 flag"], ["Taxonomy Researcher", "3 proposals"]]); // newest first
  expect(past.queryByText(/calibration_1|taxonomy_1/)).toBeNull(); // no run ids
  expect(screen.getByRole("button", { name: /Check now/ }).className).toBe("secondary");
  expect(screen.getByRole("button", { name: /Scan now/ }).className).toBe("secondary");
  expect(await screen.findAllByText(/^Last scan /)).toHaveLength(2);
});
