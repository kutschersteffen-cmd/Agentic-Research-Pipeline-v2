// Running now and the status line (spec app-a1b-layout, slice 1): AC-4 to AC-9, AC-13 to AC-21.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { RunningNow } from "../src/components/RunningNow";
import { StatusLine } from "../src/components/StatusLine";
import { HOME_KEYS, REVIEW_KEYS } from "../src/lib/keys";
import { createQueryClient } from "../src/lib/queryClient";
import { homeSentence } from "../src/lib/home";
import { logLines, runTitle, stepBar } from "../src/lib/runningNow";
import type { CallSummary, RunProgress, Stage, StageStatus } from "../src/lib/runTrace";
import type { RunManifest } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const run = (run_id: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "running", created_at: "2026-12-12T18:52:00Z", updated_at: "2026-12-12T18:52:00Z", params: {}, company_count: 1, completed_count: 0, failed_count: 0, review_count: 0, ...o }) as unknown as RunManifest;
const stages = (s: Partial<Record<Stage, StageStatus>>) =>
  Object.fromEntries((["read", "find", "extract", "check", "combine"] as Stage[]).map((k) => [k, { status: s[k] ?? "not_reached", done_fields: 0, total_fields: null, started_at: null, ended_at: null, error: null }]));
const progress = (s: Partial<Record<Stage, StageStatus>>): RunProgress => ({ companies: [{ company_id: "c1", name: "Nucor", percent: null, stages: stages(s) as never }] });
const call = (at: string, stage: Stage, field_id: string | null, error: string | null = null) => ({ company_id: "c1", created_at: `2026-12-12T${at}:00Z`, stage, field_id, error }) as unknown as CallSummary;

const R1 = run("R1", { params: { schema_name: "Standard climate profile" } });
const TRACE = progress({ read: "done", find: "done", extract: "running" });
const CALLS = [call("19:03", "find", null), call("19:05", "extract", "revenue"), call("19:07", "extract", "capex", "timeout"), call("19:08", "extract", "scope_1")];

let requests: string[] = [];
function stub(o: { runs?: RunManifest[]; waiting?: unknown; progress?: Record<string, RunProgress | number>; fail?: boolean } = {}) {
  requests = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    requests.push(url.pathname + url.search);
    if (o.fail) return json({ detail: "boom" }, 500);
    if (url.pathname === "/api/runs") return json({ runs: o.runs ?? [] });
    if (url.pathname === "/api/waiting") return json(o.waiting ?? { review: 4, decisions: 2, ballots: 0, total: 6 });
    const m = url.pathname.match(/^\/api\/runs\/(\w+)\/(progress|calls)$/);
    if (m && m[2] === "progress") {
      const p = o.progress?.[m[1]];
      return typeof p === "object" ? json(p) : json({ detail: "none" }, 404);
    }
    if (m) return json(CALLS);
    return json({});
  }));
}
const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{ui}</QueryClientProvider>);
const text = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("step bar and log (pure)", () => {
  it("counts the stage of a traced run, red when it failed (AC-14, AC-14b, AC-16b)", () => {
    expect(stepBar(R1, TRACE)).toEqual({ segments: ["done", "done", "now", "todo", "todo"], text: "extract 3/5", failed: false });
    const failed = stepBar(R1, progress({ read: "done", find: "done", extract: "failed" }));
    expect(failed).toMatchObject({ segments: ["done", "done", "failed", "todo", "todo"], text: "extract failed", failed: true });
    // Nothing running or failed: the first stage not finished; all finished: the last one.
    expect(stepBar(R1, progress({ read: "done", find: "skipped" })).text).toBe("extract 3/5");
    expect(stepBar(R1, progress({ read: "done", find: "done", extract: "done", check: "done", combine: "done" })).text).toBe("combine 5/5");
  });

  it("falls back to a company bar for untraced and pending runs (AC-16, AC-18b)", () => {
    const theme = run("R2", { run_type: "theme", company_count: 10, completed_count: 3, failed_count: 1 });
    const bar = stepBar(theme, undefined);
    expect(bar.text).toBe("companies 4/10");
    expect(bar.segments).toEqual([...Array(4).fill("done"), "now", ...Array(5).fill("todo")]);
    expect(stepBar(theme, { companies: [] }).text).toBe("companies 4/10");
    expect(stepBar(run("R7", { status: "pending", company_count: 3 }), { companies: [] })).toEqual({ segments: ["todo", "todo", "todo"], text: "queued", failed: false });
    expect(stepBar(run("R8", { status: "pending" }), TRACE).segments).toHaveLength(5);
  });

  it("keeps the last three calls, oldest first, with their field and failure (AC-15)", () => {
    expect(logLines(CALLS, "Nucor")).toEqual([
      { time: "19:05", text: "extract · Nucor · revenue" },
      { time: "19:07", text: "extract · Nucor · capex · failed" },
      { time: "19:08", text: "extract · Nucor · scope_1" },
    ]);
  });

  it("titles a run by workspace, type and schema, linking the Monitor only for extraction (AC-14, AC-16)", () => {
    expect(runTitle(R1)).toEqual({ text: "Argus View: Data extraction, Standard climate profile", href: "#/argus/monitor/R1" });
    expect(runTitle(run("R2", { run_type: "theme" }))).toEqual({ text: "Theme Lab: Thematic universe", href: "#/history/R2" });
    expect(runTitle(run("R3", { run_type: "calibration_x" })).text).toBe("Agent: calibration x");
  });

  it("writes the head's sentence, leaving out what is unknown (AC-10b, AC-11, AC-12)", () => {
    const done = run("R3", { status: "completed", created_at: "2026-12-02T09:00:00Z" });
    const item = { run_id: "R3", run_type: "extraction", item_key: "k1" } as never;
    expect(homeSentence([item], [done, R1, run("R6")])).toBe("The oldest since 2 December, in Argus View. 2 agents running.");
    expect(homeSentence([item], [done])).toBe("The oldest since 2 December, in Argus View. No agent running.");
    expect(homeSentence([], [done, R1])).toBe("1 agent running.");
    expect(homeSentence([item], null)).toBe("");
    // a question out in the Ask drawer counts as one agent, as in the status line
    expect(homeSentence([item], [done], true)).toBe("The oldest since 2 December, in Argus View. 1 agent running.");
    expect(homeSentence([], [done, R1], true)).toBe("2 agents running.");
    expect(homeSentence([item], null, true)).toBe("");
  });
});

describe("RunningNow", () => {
  it("shows one column per running run with its trace and log, newest first (AC-13 to AC-16)", async () => {
    stub({ progress: { R1: TRACE, R2: { companies: [] } } });
    const R2 = run("R2", { run_type: "theme", created_at: "2026-12-12T18:40:00Z", company_count: 10, completed_count: 3, failed_count: 1 });
    wrap(<RunningNow runs={[R2, R1, run("R3", { status: "completed" })]} />);
    expect(screen.getByRole("heading", { name: "Running now" })).toBeTruthy();
    expect(text(document.querySelector(".running-count"))).toBe("2 agents");
    const [a, b] = [...document.querySelectorAll(".running-agent")];
    expect(text(a.querySelector("a"))).toBe("Argus View: Data extraction, Standard climate profile");
    await waitFor(() => expect(text(a.querySelector(".running-step-text"))).toBe("extract 3/5"));
    await waitFor(() => expect(a.querySelectorAll(".running-log li")).toHaveLength(3));
    expect([...a.querySelectorAll(".running-log li")].map(text)).toEqual(["19:05 extract · Nucor · revenue", "19:07 extract · Nucor · capex · failed", "19:08 extract · Nucor · scope_1"]);
    expect([...a.querySelectorAll(".running-log li")].map((l) => l.className)).toEqual(["", "", "current"]);
    expect(text(b.querySelector(".running-step-text"))).toBe("companies 4/10");
    expect(text(b.querySelector(".running-log"))).toBe("No log lines yet.");
    expect(requests).toContain("/api/runs/R1/calls?company_id=c1");
    expect(requests.some((r) => r.startsWith("/api/runs/R2/calls"))).toBe(false);
  });

  it("puts a 24 px working agent mark before each column title and keeps the header's pulse dot (AC-71)", () => {
    stub({ progress: {} });
    wrap(<RunningNow runs={[R1, run("R2")]} />);
    const marks = [...document.querySelectorAll(".running-agent")].map((c) => c.querySelectorAll(".running-agent-head svg.agent-mark.work"));
    expect(marks.map((m) => m.length)).toEqual([1, 1]);
    const mark = marks[0][0];
    expect([mark.getAttribute("width"), mark.getAttribute("height"), mark.getAttribute("aria-hidden")]).toEqual(["24", "24", "true"]);
    expect(document.querySelectorAll(".running-now > header .pulse")).toHaveLength(1);
  });

  it("shows three columns and a link for the rest; a failed trace request means no log (AC-18)", async () => {
    stub({ progress: {} });
    const runs = ["R1", "R5", "R6", "R7"].map((id, i) => run(id, { created_at: `2026-12-12T19:1${i}:00Z`, company_count: 2 }));
    wrap(<RunningNow runs={runs} />);
    expect([...document.querySelectorAll(".running-agent")].map((c) => text(c.querySelector("a")))).toHaveLength(3);
    expect(text(document.querySelector(".running-more"))).toBe("+1 more running");
    expect(document.querySelector(".running-more")?.getAttribute("href")).toBe("#/history");
    expect(text(document.querySelector(".running-step-text"))).toBe("companies 0/2");
    await waitFor(() => expect(requests.length).toBeGreaterThan(0));
    expect(text(document.querySelector(".running-log"))).toBe("No log lines yet.");
  });

  it("renders and requests nothing when no run is running (AC-19)", () => {
    stub();
    wrap(<RunningNow runs={[run("R3", { status: "completed" })]} />);
    expect(document.querySelector(".running-now")).toBeNull();
    expect(requests).toEqual([]);
  });
});

describe("StatusLine", () => {
  it("shows what waits, the agents, the last sync and the page's keys (AC-4, AC-4b, AC-8)", async () => {
    stub({ runs: [R1, run("R2")] });
    wrap(<StatusLine keys={REVIEW_KEYS} home={false} />);
    await waitFor(() => expect(text(document.querySelector(".app-status-agents"))).toBe("2 agents running"));
    // Slice 3 turned the link into the wait chart's button.
    expect(text(document.querySelector(".app-status-wait"))).toBe("Wait chart 6 waiting");
    expect(document.querySelector("button.app-status-wait")?.getAttribute("aria-expanded")).toBe("false");
    // Slice 4: the agent mark replaces the pulse dot.
    const mark = document.querySelector(".app-status-agents svg.agent-mark.work")!;
    expect([mark.getAttribute("width"), mark.getAttribute("height")]).toEqual(["16", "16"]);
    expect(document.querySelectorAll(".app-status-agents svg.agent-mark")).toHaveLength(1);
    expect(document.querySelector(".app-status-agents .pulse")).toBeNull();
    expect(text(document.querySelector(".app-status-sync"))).toMatch(/^last sync \d\d:\d\d$/);
    expect(text(document.querySelector(".app-status-keys"))).toBe("J K move · A approve · E edit · R reject");
    expect(document.querySelectorAll(".app-status-keys kbd")).toHaveLength(5);
  });

  it("says so when nothing waits or runs, and has Home's keys (AC-6, AC-8)", async () => {
    stub({ runs: [run("R3", { status: "completed" })], waiting: { review: 0, decisions: 0, ballots: 0, total: 0 } });
    wrap(<StatusLine keys={HOME_KEYS} home />);
    await waitFor(() => expect(text(document.querySelector(".app-status-agents"))).toBe("No agent running"));
    expect(text(document.querySelector(".app-status-wait"))).toBe("Wait chart Nothing waiting");
    expect(document.querySelector(".pulse")).toBeNull();
    expect(text(document.querySelector(".app-status-keys"))).toBe("J K move · A approve · R reject");
  });

  it("counts a question out in the Ask drawer as an agent at work (AC-70)", async () => {
    stub({ runs: [run("R3", { status: "completed" })] });
    wrap(<StatusLine keys={[]} home={false} asking />);
    await waitFor(() => expect(text(document.querySelector(".app-status-agents"))).toBe("1 agent running"));
    expect(document.querySelectorAll(".app-status-agents svg.agent-mark.work")).toHaveLength(1);
  });

  it("has no agent mark when no agent runs (AC-70)", async () => {
    stub({ runs: [run("R3", { status: "completed" })] });
    wrap(<StatusLine keys={[]} home={false} />);
    await waitFor(() => expect(text(document.querySelector(".app-status-agents"))).toBe("No agent running"));
    expect(document.querySelector(".app-status svg.agent-mark")).toBeNull();
  });

  it("leaves out figures it could not fetch, and has empty keys on other pages (AC-7, AC-8)", async () => {
    stub({ fail: true });
    wrap(<StatusLine keys={[]} home={false} />);
    await waitFor(() => expect(requests.length).toBeGreaterThanOrEqual(2));
    expect(document.querySelector(".app-status-wait, .app-status-agents, .app-status-sync")).toBeNull();
    expect(document.querySelector(".app-status-keys")?.textContent).toBe("");
  });
});
