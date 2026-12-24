import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CompaniesListPane } from "../src/features/data_hub/companies/CompaniesListPane";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
const issuer = (name: string, more: Record<string, unknown> = {}) => ({ company_uuid: `id-${name}`, name, overdue: 0, gaps: 0, missing: 0, needs: 0, stage: 1, engaged: true, financed_t: null, ...more });

let issuers: unknown[] = [];

beforeEach(() => {
  issuers = [
    issuer("Company X", { overdue: 2, needs: 2, financed_t: 1_200_000 }),
    issuer("Company Z", { stage: 3, financed_t: 196 }),
    issuer("Company Y", { engaged: false }),
  ];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/stewardship/issuer-needs") return json({ issuers });
    if (url.pathname.startsWith("/api/companies")) return json({ total: 3, rows: [], countries: [] });
    return json([]);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const renderPane = (hash: string) => render(<QueryClientProvider client={createQueryClient()}><CompaniesListPane hash={hash} onPick={() => undefined} /></QueryClientProvider>);
const names = () => within(screen.getByRole("region", { name: "Issuers" })).getAllByRole("link").map((a) => a.querySelector(".co-issuer-name")!.textContent);

describe("the issuers in the pane of the Stewardship tab (company-360 AC-76 to AC-78)", () => {
  it("lists the issuers in the order the server gives, with needs in amber and the financed emissions", async () => {
    renderPane("#/companies/id-Company X/stewardship");
    await screen.findByRole("heading", { name: "Issuers (3)" });
    expect(names()).toEqual(["Company X", "Company Z", "Company Y"]);
    const first = within(screen.getByRole("region", { name: "Issuers" })).getAllByRole("link")[0];
    expect(first.textContent).toBe("Company X21.2 Mt");
    expect(first.querySelector(".st-late")!.textContent).toBe("2");
    expect(first.getAttribute("href")).toBe("#/companies/id-Company%20X/stewardship");
    expect(within(screen.getByRole("region", { name: "Issuers" })).getAllByRole("link")[1].textContent).toBe("Company Z196 t");
    expect(screen.queryByText("My coverage")).toBeNull();
  });

  it("filters by needs, escalation and no topic", async () => {
    renderPane("#/companies/id-Company X/stewardship/a1");
    await screen.findByRole("heading", { name: "Issuers (3)" });
    for (const [filter, only] of [["Needs action", "Company X"], ["Escalated", "Company Z"], ["Unengaged", "Company Y"]]) {
      fireEvent.click(screen.getByRole("button", { name: filter }));
      expect(names()).toEqual([only]);
    }
    fireEvent.click(screen.getByRole("button", { name: "All issuers" }));
    expect(names()).toHaveLength(3);
  });

  it("searches the names", async () => {
    renderPane("#/companies/id-Company X/stewardship");
    await screen.findByRole("heading", { name: "Issuers (3)" });
    fireEvent.change(screen.getByLabelText("Search issuers"), { target: { value: "company z" } });
    await waitFor(() => expect(names()).toEqual(["Company Z"]));
  });

  it("keeps the list when the tab changes, until the person picks the other one", async () => {
    const client = createQueryClient();
    const pane = (hash: string) => <QueryClientProvider client={client}><CompaniesListPane hash={hash} onPick={() => undefined} /></QueryClientProvider>;
    const { rerender } = render(pane("#/companies/id-Company X/overview"));
    await screen.findByRole("heading", { name: "My coverage" });
    rerender(pane("#/companies/id-Company X/stewardship"));
    expect(screen.getByRole("heading", { name: "My coverage" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Issuers" }));
    await screen.findByRole("heading", { name: "Issuers (3)" });
    rerender(pane("#/companies/id-Company X/ledger"));
    expect(screen.getByRole("link", { current: "page" }).textContent).toContain("Company X");
    expect(screen.getByRole("heading", { name: "Issuers (3)" })).toBeTruthy();
  });

  it("the other tabs keep the pane of coverage and saved groups", async () => {
    renderPane("#/companies/id-Company X/overview");
    expect(await screen.findByText("My coverage")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /Issuers/ })).toBeNull();
  });
});
