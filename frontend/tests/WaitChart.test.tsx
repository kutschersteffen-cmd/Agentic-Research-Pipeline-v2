// The wait chart (spec app-a1b-layout, slice 3): AC-59 to AC-67.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { StatusLine } from "../src/components/StatusLine";
import { WAIT_KEY } from "../src/lib/keys";
import { dropOverlay, pushOverlay } from "../src/lib/overlays";
import { createQueryClient } from "../src/lib/queryClient";
import { chartDays, columnOf, markHref, waitLanes } from "../src/lib/waitChart";
import type { ReviewItem, RunManifest } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
// Local dates, so the test holds in any time zone.
const at = (month: number, day: number, hour = 9) => new Date(2026, month - 1, day, hour).toISOString();
const NOW = new Date(2026, 11, 12, 19, 20);
const run = (run_id: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "completed", created_at: at(12, 2), updated_at: at(12, 2), params: {}, company_count: 1, completed_count: 0, failed_count: 0, review_count: 0, ...o }) as unknown as RunManifest;
const item = (run_id: string, item_key: string, o: Record<string, unknown> = {}) =>
  ({ item_key, kind: "value", run_id, run_type: "extraction", payload: { name: `Co ${item_key}`, field_id: "revenue" }, state: "pending", escalated: false, high_risk: false, decision: null, ...o }) as unknown as ReviewItem;

const R1 = run("R1", { status: "running", created_at: at(12, 12, 18), company_count: 5, completed_count: 2 });
const R2 = run("R2", { run_type: "theme", status: "running", created_at: at(12, 12, 17), company_count: 10, completed_count: 3 });
const R3 = run("R3");
const R4 = run("R4", { run_type: "theme", created_at: at(12, 9) });
const ITEMS = [item("R3", "k1"), item("R3", "k2"), item("R3", "k3"), item("R4", "t1", { run_type: "theme", payload: { name: "Siemens", activity_name: "Electrolysers" } })];

function stub(items: ReviewItem[] = ITEMS) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/runs") return json({ runs: [R1, R2, R3, R4] });
    if (url.pathname === "/api/waiting") return json({ review: 4, decisions: 2, ballots: 0, total: 6 });
    if (url.pathname === "/api/review/items") return json({ items });
    return json({ companies: [] });
  }));
}
const wrap = (home = false) => render(<QueryClientProvider client={createQueryClient()}><StatusLine keys={[WAIT_KEY]} home={home} /></QueryClientProvider>);
const key = (k: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(document.body, { key: k, ...init });
const firstMark = () => waitFor(() => document.querySelectorAll("button.wait-mark")[0] ?? Promise.reject(new Error("no mark")));
const opened = async () => {
  wrap();
  fireEvent.click(await screen.findByRole("button", { name: /Wait chart/ }));
  return screen.findByRole("heading", { name: /^Waiting/ });
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  stub();
  vi.setSystemTime(NOW);
  window.location.hash = "#/history";
});
afterEach(() => {
  cleanup();
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("wait chart layout (pure)", () => {
  const days = chartDays(NOW);
  it("has seven local days ending today, and puts older and undated items in the first column (AC-61)", () => {
    expect(days).toHaveLength(7);
    expect([days[0].getDate(), days[6].getDate()]).toEqual([6, 12]);
    expect(columnOf(at(12, 2), days)).toBe(0);
    expect(columnOf(at(12, 9), days)).toBe(3);
    expect(columnOf(at(12, 12, 18), days)).toBe(6);
    expect(columnOf(undefined, days)).toBe(0);
  });
  it("shows three marks per cell, oldest first, and counts the rest; running runs go to their workspace (AC-62, AC-62b, AC-63)", () => {
    const five = ["k1", "k2", "k3", "k4", "k5"].map((k) => item("R3", k));
    const lanes = waitLanes([...five, ITEMS[3]], [R1, R2, R3, R4], days);
    expect(lanes.map((l) => l.workspace.id)).toEqual(["argus", "rdLab", "stewardiq", "transitionIntel", "dataHub"]);
    expect(lanes[0].open).toBe(5);
    expect(lanes[0].cells[0].marks.map((m) => m.item.item_key)).toEqual(["k1", "k2", "k3"]);
    expect(lanes[0].cells[0].more).toBe(2);
    expect(lanes[0].running.map((r) => r.run_id)).toEqual(["R1"]);
    expect(lanes[1].cells[3].marks).toHaveLength(1);
    expect(lanes[1].running.map((r) => r.run_id)).toEqual(["R2"]);
    expect(lanes[2].open).toBe(0);
  });
  it("sends a mark to the Argus review or the run's review (AC-65, AC-66)", () => {
    expect(markHref(ITEMS[0])).toBe("#/argus/review/R3/k1");
    expect(markHref(ITEMS[3])).toBe("#/review/theme/R4");
  });
});

describe("wait chart sheet", () => {
  it("opens from the button with a focused heading, day headers, lanes and marks (AC-59 to AC-62b)", async () => {
    const heading = await opened();
    expect(screen.getByRole("button", { name: /Wait chart/ }).getAttribute("aria-expanded")).toBe("true");
    expect(heading.textContent).toBe("Waiting, 6 Dec to 12 Dec");
    expect(document.activeElement).toBe(heading);
    const sheet = screen.getByRole("region", { name: "Wait chart" });
    expect(sheet.matches("section.wait-sheet")).toBe(true);
    const heads = [...sheet.querySelectorAll('[role="columnheader"]')].map((e) => e.textContent).filter(Boolean);
    expect(heads).toEqual(["6 Dec and before", "7 Dec", "8 Dec", "9 Dec", "10 Dec", "11 Dec", "today"]);
    const names = [...sheet.querySelectorAll(".wait-name a")].map((e) => e.textContent);
    expect(names).toEqual(["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]);
    await waitFor(() => expect(sheet.querySelector(".wait-name")?.textContent).toBe("Argus View 3 open "));
    expect(within(sheet.querySelectorAll<HTMLElement>(".wait-name")[2]).getByText("2 stewardship decisions")).toBeTruthy();
    const marks = sheet.querySelectorAll("button.wait-mark");
    await waitFor(() => expect(sheet.querySelectorAll("button.wait-mark")).toHaveLength(4));
    expect(marks[0].getAttribute("aria-label")).toBe("Co k1 · revenue, waiting since 2 Dec");
    await waitFor(() => expect(sheet.querySelectorAll("a.wait-run")).toHaveLength(2));
    expect([...sheet.querySelectorAll("a.wait-run")].map((a) => a.textContent)).toEqual(["companies 2/5", "companies 3/10"]);
    for (const run of sheet.querySelectorAll("a.wait-run")) {
      expect(run.querySelectorAll("svg.agent-mark.work")).toHaveLength(1);
      expect(run.querySelector("svg.agent-mark")?.getAttribute("width")).toBe("16");
      expect(run.querySelector(".pulse")).toBeNull();
    }
  });

  it("closes with Escape, returning focus to the button, and toggles with W (AC-64)", async () => {
    await opened();
    const button = screen.getByRole("button", { name: /Wait chart/ });
    key("Escape");
    expect(screen.queryByRole("region", { name: "Wait chart" })).toBeNull();
    expect(document.activeElement).toBe(button);
    key("w");
    expect(await screen.findByRole("region", { name: "Wait chart" })).toBeTruthy();
    key("w");
    expect(screen.queryByRole("region", { name: "Wait chart" })).toBeNull();
  });

  it("leaves Escape to a newer panel, then closes (AC-64b)", async () => {
    await opened();
    act(() => pushOverlay("ask"));
    key("Escape");
    expect(screen.getByRole("region", { name: "Wait chart" })).toBeTruthy();
    act(() => dropOverlay("ask"));
    key("Escape");
    expect(screen.queryByRole("region", { name: "Wait chart" })).toBeNull();
  });

  it("ignores W in a field, with Ctrl, or while a modal dialog is open (AC-64c)", async () => {
    wrap();
    await screen.findByRole("button", { name: /Wait chart/ });
    const input = document.body.appendChild(document.createElement("input"));
    fireEvent.keyDown(input, { key: "w" });
    key("w", { ctrlKey: true });
    const dialog = document.body.appendChild(document.createElement("dialog"));
    dialog.setAttribute("open", "");
    key("w");
    expect(screen.queryByRole("region", { name: "Wait chart" })).toBeNull();
  });

  it("goes to the review from a mark on another page, and chooses the item on Home (AC-65, AC-66, AC-66b)", async () => {
    await opened();
    fireEvent.click(await firstMark());
    expect(window.location.hash).toBe("#/argus/review/R3/k1");
    cleanup();

    const chosen = vi.fn();
    window.addEventListener("arp:choose-item", (e) => chosen((e as CustomEvent).detail));
    window.location.hash = "#/home";
    wrap(true);
    fireEvent.click(await screen.findByRole("button", { name: /Wait chart/ }));
    await screen.findByRole("heading", { name: /^Waiting/ });
    fireEvent.click(await firstMark());
    expect(chosen).toHaveBeenCalledWith(expect.objectContaining({ run_id: "R3", item_key: "k1" }));
    expect(screen.queryByRole("region", { name: "Wait chart" })).toBeNull();
  });
});
