// Spec nine-medium-ux-findings, slice 1: notes typed once, and days typed as text on the Log contact page.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { setLeaveGuard } from "../src/lib/leaveGuard";
import { dayText, parseDay } from "../src/lib/day";
import { createQueryClient } from "../src/lib/queryClient";
import { LogContactPage } from "../src/features/stewardiq/desk/LogContactPage";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const OPEN = { engagement_id: "e1", company_id: "isin_A", theme: "AI", open: true, step: "Contacted", steps: [], promises: [], objectives: [{ objective_id: "o1", description: "Publish a plan", target_date: "2099-01-01" }] };
let posts: { path: string; body: Record<string, unknown> }[] = [];
let readFails = false;

beforeEach(() => {
  posts = [];
  readFails = false;
  setMe({ user_id: "u", name: "Ana", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method === "POST") {
      if (pathname.endsWith("/notes/read") && readFails) return json({ detail: "The model did not answer." }, 502);
      posts.push({ path: pathname, body: await request.json() });
      return json(pathname.endsWith("/contacts") ? { contact_id: "c9" } : { fields: [] });
    }
    if (pathname.endsWith("/desk/model")) return json({ ready: true });
    if (pathname.includes("/desk/lists/")) return json({ year: 2026, version: 1, holdings_as_of: null, held_companies: null, history: [], companies: [{ company_uuid: "c-a", themes: ["ai"], individual_theme: null, lead: "Ben" }] });
    if (pathname.endsWith("/stewardship")) return json({ programmes: [], engagements: [OPEN], contacts: [] });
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
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const byHand = async () => { fireEvent.click(await screen.findByRole("button", { name: "Fill in by hand" })); await screen.findByLabelText("What was said"); };

describe("a day typed as text", () => {
  it("is read in four forms and written as 31 Dec 2026", () => {
    for (const text of ["31 Dec 2026", "31 December 2026", "31.12.2026", "2026-12-31", " 31 dec 2026 "]) expect(parseDay(text)).toBe("2026-12-31");
    expect(parseDay("1 Sept 2026")).toBe("2026-09-01");
    expect(dayText("2026-09-01")).toBe("1 Sep 2026");
  });
  it("is nothing for a day that does not exist or another order", () => {
    for (const text of ["01/02/2026", "31 Feb 2026", "soon", "32.01.2026", "31 Dex 2026", ""]) expect(parseDay(text)).toBeNull();
  });
});

describe("Log contact: the notes are typed once", () => {
  it("fills What was said with the trimmed notes by hand, and keeps the notes above", async () => {
    open();
    await screen.findByRole("button", { name: "Fill in by hand" });
    type("Notes", "  They plan the exit for 2030. ");
    await byHand();
    expect(field("What was said").value).toBe("They plan the exit for 2030.");
    expect((screen.getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("  They plan the exit for 2030. ");
    type("Notes", "Another text");
    expect(field("What was said").value).toBe("They plan the exit for 2030.");
  });
  it("leaves it empty without notes", async () => {
    open();
    await byHand();
    expect(field("What was said").value).toBe("");
  });
  it("takes the message of a failed read away once it is filled in by hand", async () => {
    readFails = true;
    open();
    await screen.findByRole("button", { name: "Read notes" });
    type("Notes", "A call");
    fireEvent.click(screen.getByRole("button", { name: "Read notes" }));
    expect(await screen.findByText("The model did not answer.")).toBeTruthy();
    await byHand();
    expect(screen.queryByText("The model did not answer.")).toBeNull();
  });
});

describe("Log contact: days are typed", () => {
  it("shows the date of the contact as 31 Dec 2026 style text", async () => {
    open();
    await byHand();
    expect(field("Date").value).toMatch(/^\d{1,2} [A-Z][a-z]{2} \d{4}$/);
    expect(field("Date").placeholder).toBe("Day month year");
  });
  it("turns 31.12.2026 into 31 Dec 2026 on leaving, and sends 2026-12-31", async () => {
    open();
    await byHand();
    type("What was said", "Call"); type("Next step", "Send"); type("Next step due", "31.12.2026");
    fireEvent.blur(field("Next step due"));
    expect(field("Next step due").value).toBe("31 Dec 2026");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts.some((p) => p.path.endsWith("/contacts"))).toBe(true));
    expect(posts.find((p) => p.path.endsWith("/contacts"))?.body).toMatchObject({ next_step: { due: "2026-12-31" } });
  });
  it("sends 1 Sept 2026 as 2026-09-01 (AC-79)", async () => {
    open();
    await byHand();
    type("What was said", "Call"); type("Next step", "Send"); type("Next step due", "1 Sept 2026");
    fireEvent.blur(field("Next step due"));
    expect(field("Next step due").value).toBe("1 Sep 2026");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts.some((p) => p.path.endsWith("/contacts"))).toBe(true));
    expect(posts.find((p) => p.path.endsWith("/contacts"))?.body).toMatchObject({ next_step: { due: "2026-09-01" } });
  });
  it.each(["01/02/2026", "31 Feb 2026", "soon"])("keeps %s as typed, says how to write it and sends nothing", async (text) => {
    open();
    await byHand();
    type("What was said", "Call"); type("Next step", "Send"); type("Next step due", text);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Write the date as 31 Dec 2026.")).toBeTruthy();
    expect(field("Next step due").value).toBe(text);
    expect(posts.filter((p) => p.path.endsWith("/contacts"))).toHaveLength(0);
  });
  it("takes no day after today for the date of the contact", async () => {
    open();
    await byHand();
    type("What was said", "Call"); type("Date", "1 Jan 2999");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("The date cannot be after today.")).toBeTruthy();
    expect(posts.filter((p) => p.path.endsWith("/contacts"))).toHaveLength(0);
  });
  it("has a button that opens the calendar", async () => {
    open();
    await byHand();
    expect(screen.getAllByRole("button", { name: "Choose a date" }).length).toBeGreaterThan(0);
  });
});
