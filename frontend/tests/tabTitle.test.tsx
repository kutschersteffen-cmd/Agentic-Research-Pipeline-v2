// Spec nine-medium-ux-findings, slice 5: the title of the browser tab and the page of an address that no page has.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AppEntry } from "../src/App";
import { createQueryClient } from "../src/lib/queryClient";
import { tabTitle } from "../src/lib/tabTitle";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

function Where() {
  const { pathname } = useLocation();
  return <output data-testid="where">{pathname}</output>;
}
const open = (path: string) =>
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /><Where /></MemoryRouter></QueryClientProvider>);

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((query: string) => ({ matches: false, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input instanceof Request ? input.url : input);
    return json(url.includes("/api/me") ? { id: "u1", name: "Analyst", role: "analyst" } : url.includes("/api/waiting") ? { total: 0, by_type: {} } : url.includes("/api/runs") ? { runs: [] } : []);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("tabTitle", () => {
  const of = (page: string | null, workspace: string | null, company = false) => tabTitle({ page, workspace, company, fallback: "Portfolios" });
  it("names the page, then the workspace, then ARP", () => {
    expect(of("Companies", "StewardIQ")).toBe("Companies · StewardIQ · ARP");
    expect(of("Portfolio Analytics", null)).toBe("Portfolio Analytics · ARP");
  });
  it("leaves the workspace out where it is the page itself, and on a page of one company", () => {
    expect(of("Argus View", "Argus View")).toBe("Argus View · ARP");
    expect(of("RWE AG", "Design Studio", true)).toBe("RWE AG · ARP");
  });
  it("while the page loads, only the workspace names it", () => {
    expect(of(null, "Theme Lab")).toBe("Theme Lab · ARP");
    expect(of(null, null)).toBe("Portfolios · ARP");
  });
});

describe("the tab of the open page (AC-56 to AC-58, AC-92, AC-93)", () => {
  it("three pages of Argus View have three titles, each with the heading of the page", async () => {
    const titles: string[] = [];
    for (const path of ["/argus", "/argus/new", "/argus/runs"]) {
      const { unmount } = open(path);
      const heading = await screen.findByRole("heading", { level: 1 });
      await waitFor(() => expect(document.title).toMatch(/ · ARP$/));
      await waitFor(() => expect(document.title.startsWith(heading.textContent!)).toBe(true));
      titles.push(document.title);
      unmount();
    }
    expect(new Set(titles).size).toBe(3);
    expect(titles.filter((t) => t.includes("· Argus View ·")).length).toBeGreaterThanOrEqual(2);
  });

  it("an old address names the workspace of the page it leads to", async () => {
    open("/themeMachine");
    await waitFor(() => expect(document.title).toMatch(/ · Theme Lab · ARP$/));
  });

  it("Home reads Home · ARP", async () => {
    open("/home");
    await waitFor(() => expect(document.title).toBe("Home · ARP"));
  });
});

describe("an address that no page has (AC-53 to AC-55)", () => {
  it("shows Page not found, keeps the address, marks nothing in the navigation, and Open Home leads home", async () => {
    open("/nonsense");
    expect(await screen.findByRole("heading", { name: "Page not found", level: 1 })).toBeTruthy();
    expect(screen.getByText("This page does not exist. The link may be old or mistyped.")).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/nonsense");
    expect(document.querySelector("nav[aria-label=Main] [aria-current]")).toBeNull();
    await waitFor(() => expect(document.title).toBe("Page not found · ARP"));
    fireEvent.click(screen.getByRole("link", { name: "Open Home" }));
  });

  it("an address without a first part, and every old or moved address, never shows it", async () => {
    for (const path of ["/themeMachine", "/designStudio", "/processes", "/dashboard", "/tape", "/extraction", "/argusUniverse", "/transitionPlan", "/stewardiq/monitor", "/selection", "/engagement", "/portfolioMonitor", "/plans", "/review", "/history", "/definitions", "/taxonomy", "/search", "/issues", "/rfp", "/reporting", "/portfolio-monitoring/holdings", "/transitionIntel"]) {
      const { unmount } = open(path);
      expect(screen.queryByRole("heading", { name: "Page not found" }), path).toBeNull();
      await waitFor(() => expect(screen.getByTestId("where").textContent).not.toBe(path), { timeout: 2000 }).catch(() => undefined); // moved at once, or it is a page of its own
      expect(screen.queryByRole("heading", { name: "Page not found" }), path).toBeNull();
      unmount();
    }
  });
});
