// Spec six-severe-ux-findings, slice 3: Log contact asks before typed text is lost.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { canLeave, setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { LogContactPage } from "../src/features/stewardiq/desk/LogContactPage";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const OPEN = { engagement_id: "e1", company_id: "isin_A", theme: "AI", open: true, step: "Contacted", steps: [], promises: [], objectives: [{ objective_id: "o1", description: "Publish a plan", target_date: "2099-01-01" }] };

beforeEach(() => {
  setMe({ user_id: "u", name: "Ana", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL(new Request(input, init).url);
    if (pathname.endsWith("/desk/model")) return json({ ready: false });
    if (pathname.includes("/desk/lists/")) return json({ year: 2026, version: 1, holdings_as_of: null, held_companies: null, history: [], companies: [{ company_uuid: "c-a", themes: ["ai"], individual_theme: null, lead: "Ben" }] });
    if (pathname.endsWith("/stewardship")) return json({ programmes: [], engagements: [OPEN], contacts: [] });
    if (pathname === "/api/companies") return json([{ id: "c-a", name: "Alpha Steel", identifiers: [] }]);
    if (pathname === "/api/companies/c-a") return json({ id: "c-a", name: "Alpha Steel", identifiers: [] });
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); setLeaveGuard(null); vi.unstubAllGlobals(); setMe(null); });

const open = () => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={["/stewardiq/log?company=c-a"]}><PanelHost><Routes><Route path="/stewardiq/log" element={<LogContactPage />} /></Routes></PanelHost></MemoryRouter>
  </QueryClientProvider>,
);
const leave = (queryOnly = false) => { let ok = true; act(() => { ok = canLeave(queryOnly); }); return ok; };
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("Log contact", () => {
  it("asks for typed notes, also when only the query of the address changes", async () => {
    open();
    await screen.findByRole("button", { name: "Fill in by hand" });
    expect(leave(true)).toBe(true);
    type("Notes", "Call with the CFO");
    expect((screen.getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("Call with the CFO");
    expect(leave(true)).toBe(false);
    expect(screen.getByText("What you changed here is lost.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect((screen.getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("Call with the CFO");
  });

  it("does not ask when nothing is typed, or when the notes are empty again", async () => {
    open();
    await screen.findByRole("button", { name: "Fill in by hand" });
    expect(leave()).toBe(true);
    type("Notes", "x");
    type("Notes", "");
    expect(leave()).toBe(true);
  });

  it("does not ask after Cancel", async () => {
    open();
    await screen.findByRole("button", { name: "Fill in by hand" });
    type("Notes", "Call with the CFO");
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    expect(leave()).toBe(true);
  });

  it("asks before Choose another when a field filled in by hand would be lost, and not otherwise", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Fill in by hand" }));
    fireEvent.click(await screen.findByRole("button", { name: "Choose another" }));
    expect(screen.queryByText("Discard your changes?")).toBeNull(); // nothing typed: the company is gone
    expect(screen.getByLabelText("Company")).toBeTruthy();
  });

  it("asks before Choose another once a field is typed, and goes on at Discard", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Fill in by hand" }));
    fireEvent.change(await screen.findByLabelText("What was said"), { target: { value: "They will publish a plan" } });
    fireEvent.click(screen.getByRole("button", { name: "Choose another" }));
    expect(screen.getByRole("heading", { name: "Discard your changes?" })).toBeTruthy();
    expect(screen.queryByLabelText("Company")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.getByLabelText("Company")).toBeTruthy();
    await waitFor(() => expect(leave()).toBe(true)); // the fields are gone with their text
  });

  it("asks before another kind when a field is typed", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Fill in by hand" }));
    fireEvent.change(await screen.findByLabelText("What was said"), { target: { value: "They will publish a plan" } });
    fireEvent.click(screen.getByRole("radio", { name: "Shareholder meeting" }));
    expect(screen.getByRole("heading", { name: "Discard your changes?" })).toBeTruthy();
  });

  it("says so when the save gets no answer for 30 seconds, with the list of its engagement (AC-68)", async () => {
    const answer = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => (new Request(input, init).method === "POST" ? new Promise<Response>(() => {}) : answer(input, init)));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Fill in by hand" }));
    fireEvent.change(await screen.findByLabelText("What was said"), { target: { value: "They will publish a plan" } });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
      await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
      expect(screen.getByRole("alert").textContent).toContain("No answer yet. It may have been saved. Your text is still here.");
      expect(screen.getByRole("link", { name: "See the list" }).getAttribute("href")).toBe("#/engagements");
      expect(screen.getByRole("button", { name: "Save again" })).toBeTruthy();
      expect((screen.getByLabelText("What was said") as HTMLTextAreaElement).value).toBe("They will publish a plan");
    } finally {
      vi.useRealTimers();
    }
  });
});
