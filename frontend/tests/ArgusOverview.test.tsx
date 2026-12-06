// Argus target state, slice 1 (spec argus-target-state): tab row, process cards, runs table columns, needs-you list.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { WorkspaceRow } from "../src/components/WorkspaceRow";
import { ArgusStart } from "../src/pages/ArgusStart";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const ago = (minutes: number) => new Date(Date.now() - minutes * 60000).toISOString();

const run = { run_id: "r1", run_type: "extraction", status: "completed", created_at: "2026-11-29T10:00:00Z", updated_at: "2026-11-29T10:30:00Z", company_count: 10,
  params: { schema_name: "Transition capex, R&D and redline facts", started_by: "u1", started_by_name: "Alice" }, review_count: 0 };
const flow = { flow_id: "f1", run_id: "r1", step: 5, companies: [], started_from: "Saved universe", started_by: "u1", started_by_name: "Alice", created_at: "2026-11-29T09:00:00Z" };
const item = (n: number) => ({ run_id: "r1", run_type: "extraction", kind: n === 2 ? "conflict" : "value", item_key: `k${n}`, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: "RWE AG", field: { field_name: `Field ${n}`, value: n, value_state: "found", unit: null } } });

function stub(chats: unknown[]) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const path = new URL(url, "http://x").pathname;
    if (path === "/api/runs") return json({ runs: [run] });
    if (path === "/api/argus/flows") return json({ flows: [flow] });
    if (path === "/api/review/items") return json({ items: [1, 2, 3, 4, 5, 6].map(item) });
    if (path === "/api/desk/chats") return json(chats);
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    return json({ detail: `unrouted ${path}` }, 500);
  }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Argus tab row", () => {
  it("lists the six tabs in order and marks the one the route names", () => {
    render(<WorkspaceRow hash="#/argus/ledger/rwe" />);
    const nav = screen.getByRole("navigation", { name: "Argus" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((l) => [l.textContent, l.getAttribute("href")])).toEqual([
      ["Overview", "#/argus"], ["New extraction", "#/argus/new"], ["Research Desk", "#/argus/desk"],
      ["Company ledger", "#/argus/ledger"], ["Ratings", "#/argus/ratings"], ["Walkthrough", "#/argusWalkthrough"], ["Extraction settings", "#/argus/settings"],
    ]);
    expect(links.filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent)).toEqual(["Company ledger"]);
  });
});

describe("Argus tab row on the Research Desk", () => {
  it("marks Research Desk when the row is forced onto a desk route", () => {
    render(<WorkspaceRow argus hash="#/argus/desk/7" />);
    const links = within(screen.getByRole("navigation", { name: "Argus" })).getAllByRole("link");
    expect(links.filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent)).toEqual(["Research Desk"]);
  });

  it("does not set Overview in bold, so only one tab looks selected", () => {
    const { container } = render(<WorkspaceRow argus hash="#/argus/desk/7" />);
    expect(container.querySelector(".ws-row-name")).toBeNull();
  });
});

describe("Argus overview", () => {
  it("shows both process cards, the new columns and the needs-you list", async () => {
    stub([{ id: 1, title: "Low-carbon capex, RWE vs E.ON", updated_at: ago(12), turns: 1 }]);
    render(<ArgusStart />);
    const desk = await screen.findByRole("region", { name: "Research Desk · quick look" });
    expect(within(desk).getByRole("link", { name: /Drop reports here, from any companies/ }).getAttribute("href")).toBe("#/argus/desk");
    await waitFor(() => expect(within(desk).getByText("Last question: Low-carbon capex, RWE vs E.ON · 12 min ago")).toBeTruthy());

    const extract = screen.getByRole("region", { name: "Extract and score" });
    expect(within(extract).getByText("Transition capex, R&D and redline facts · 10 companies · 6 values wait for you")).toBeTruthy();
    expect(within(extract).getByRole("link", { name: "Check 6 values →" }).getAttribute("href")).toBe("#/argus/f1/5");

    const table = screen.getByRole("table", { name: "Runs" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Run", "Companies", "Step", "Started from", "Settings", "Status", "Actions"]);
    expect(within(table).getByText("Saved universe")).toBeTruthy();
    expect(within(table).getByText("Standard")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /Your extractions/ }).textContent).toContain("1 run");

    const needs = screen.getByRole("region", { name: "Needs you across flows" });
    expect(needs.querySelector("h2")?.textContent).toContain("4 of 6");
    const rows = within(needs).getAllByRole("listitem");
    expect(rows).toHaveLength(4);
    expect(rows[0].textContent).toContain("Awaiting review");
    expect(rows[1].textContent).toContain("Conflict");
    expect(within(rows[0]).getByRole("link", { name: "Review →" }).getAttribute("href")).toBe("#/argus/f1/5/k1");
  });

  it("says no question has been asked when the Desk has no chats", async () => {
    stub([]);
    render(<ArgusStart />);
    const desk = await screen.findByRole("region", { name: "Research Desk · quick look" });
    await waitFor(() => expect(within(desk).getByText("No questions yet.")).toBeTruthy());
    fireEvent.click(screen.getByRole("link", { name: /3 Fields and settings/ }));
    expect(screen.getByText("Showing step 3 Fields and settings only.")).toBeTruthy();
  });
});
