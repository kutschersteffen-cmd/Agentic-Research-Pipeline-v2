// A person always sees what happens: a click that works, a run that has gone quiet, a read that failed (never "nothing").
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkingLine } from "../src/components/ElapsedLine";
import { QuietRun } from "../src/components/QuietRun";
import { InboxBadge } from "../src/components/workbench/railParts";
import { RisksPage } from "../src/features/rd_lab/risks/RisksPage";
import { refineWorkText } from "../src/lib/agent";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { quietText } from "../src/lib/runs";
import { workbench } from "../src/lib/transitionWorkbench";
import { ResearchPane } from "../src/pages/transition/ResearchPane";
import { PanelHost } from "./PanelHost";

const NOW = Date.parse("2026-12-29T10:00:00Z");
const run = (minutes: number, over = {}) => ({ status: "running" as const, updated_at: new Date(NOW - minutes * 60_000).toISOString(), batch_wait: null, ...over });
afterEach(() => { cleanup(); setMe(null); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("a running run that has gone quiet", () => {
  it("is named after ten minutes, with the time", () => {
    expect(quietText(run(9), NOW)).toBeNull();
    expect(quietText(run(12), NOW)).toBe("No update for 12 min");
    expect(quietText(run(125), NOW)).toBe("No update for 2 h 5 min");
  });
  it("is not named when it waits for a batch, is over, or has no readable time", () => {
    expect(quietText(run(60, { batch_wait: { batch_id: "b", request_count: 1, submitted_at: "", status: "" } }), NOW)).toBeNull();
    expect(quietText(run(60, { status: "completed" }), NOW)).toBeNull();
    expect(quietText(run(60, { updated_at: "" }), NOW)).toBeNull();
  });
  it("appears by itself while the page stays open and nothing else changes", () => {
    vi.useFakeTimers({ now: NOW });
    render(<QuietRun run={run(9)} />);
    expect(screen.queryByRole("status")).toBeNull();
    act(() => { vi.advanceTimersByTime(61_000); });
    expect(screen.getByRole("status").textContent).toBe("No update for 10 min");
  });
});

it("the line of a working agent counts from the start of the work, also after a reload", () => {
  vi.useFakeTimers({ now: NOW });
  render(<WorkingLine since={new Date(NOW - 65_000).toISOString()}>ARP changes the slides</WorkingLine>);
  expect(screen.getByRole("status").textContent).toBe("ARP changes the slides, 1:05");
});

it("the line of quick work shows no time for the first seconds", () => {
  vi.useFakeTimers({ now: NOW });
  render(<WorkingLine>Searching</WorkingLine>);
  expect(screen.getByRole("status").textContent).toBe("Searching");
  act(() => { vi.advanceTimersByTime(6000); });
  expect(screen.getByRole("status").textContent).toBe("Searching, 0:06");
});

it("a Refine turn says what ARP does and how far it is", () => {
  expect(refineWorkText("deck", { done: 0, total: 0 })).toBe("ARP changes the slides");
  expect(refineWorkText("rfp", { done: 0, total: 0 })).toBe("ARP reads the answers and decides which ones to change");
  expect(refineWorkText("rfp", { done: 2, total: 5 })).toBe("ARP rewrites the answers, 2 of 5 done");
});

it("an Inbox nobody could read is marked, but not with the amber count", () => {
  const { container, rerender } = render(<InboxBadge count="?" />);
  expect(container.querySelector(".wb-unknown")?.textContent).toBe("?");
  expect(container.querySelector(".wb-count")).toBeNull();
  rerender(<InboxBadge count={3} />);
  expect(container.querySelector(".wb-count")?.textContent).toBe("3");
  rerender(<InboxBadge count={null} />);
  expect(container.textContent).toBe("");
});

it("a decision about a risk category works visibly, and says so when it was not saved", async () => {
  setMe({ user_id: "pia", name: "Pia", role: "approver", approves_own: false } as never);
  let refuse = () => {};
  const work = { collection: "x", finished_at: "2026-12-28T10:00:00Z", scope: { kind: "all", value: "" }, run: null, years_run: null, losses_companies: 2, decisions: { names: {}, losses: "open" }, companies: 1, open_theses: {}, sectors: [], themes: [] };
  const overview = {
    areas: ["Finance"], statements: 1, unread: 0, uncertain: 0, nowhere: 0, nowhere_examples: [], losses: 2, losses_companies: 2, wording: null, naming: null,
    categories: [{ key: "fx", name: "Exchange rates", area: "Finance", line: "price", about: "About it" }],
    companies: [{ company_id: "c1", name: "Alpha", sector: "Industrials", url: "https://example.org/1", names: [0], at: [0, 0] }],
  };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    if (request.method === "PUT") return new Promise<Response>((done) => { refuse = () => done(Response.json({ detail: "The store is locked" }, { status: 503 })); });
    return Response.json(request.url.endsWith("/overview") ? overview : work);
  });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/risks/all"]}><PanelHost><RisksPage params={["all"]} /></PanelHost></MemoryRouter></QueryClientProvider>);
  const leave = await screen.findByRole("button", { name: "Leave it out" });
  fireEvent.click(leave);
  await waitFor(() => expect(leave.getAttribute("aria-busy")).toBe("true"));
  refuse();
  expect((await screen.findByRole("alert")).textContent).toContain("The store is locked");
});

describe("the research agent of Transition Barriers", () => {
  const agent = { label: "Barrier Research Agent", run: () => new Promise<never>(() => {}) };
  const show = () => render(<ResearchPane agent={agent} onDraft={() => {}} onOpen={() => {}} />);
  it("does not call the sources missing when they could not be read", async () => {
    vi.spyOn(workbench.research, "latestSession").mockRejectedValue(new Error("503: down"));
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("could not be loaded");
    expect(screen.queryByText(/None yet/)).toBeNull();
  });
  it("names the agent and its sources while it drafts, and only that button works", async () => {
    vi.spyOn(workbench.research, "latestSession").mockResolvedValue({ session_id: "s", approved: [{ source_id: "a", title: "IEA", doc_id: null }] } as never);
    show();
    const draft = await screen.findByRole("button", { name: "Draft with Barrier Research Agent" });
    await waitFor(() => expect((draft as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(draft);
    expect(await screen.findByText("Barrier Research Agent drafts from 1 approved source")).toBeTruthy();
    expect(draft.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByRole("button", { name: "Search" }).getAttribute("aria-busy")).toBe("false");
  });
});
