// Facts beside each other are held apart by an em space, never by a middle dot, and links carry no arrow (DESIGN.md, "The No Dots, No Capitals Rule").
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AskCard } from "../src/components/AskCards";
import { CheckList } from "../src/components/CheckList";
import { ReviewItemFields } from "../src/components/RunReviewList";
import { SmartSearchRows } from "../src/components/SmartSearchRows";
import { ThemeEvidenceList } from "../src/components/ThemeEvidenceList";
import { QuestionStep } from "../src/features/rd_lab/research/QuestionStep";
import { RevenueBars } from "../src/features/data_hub/companies/RevenueBars";
import { ModelCalls } from "../src/pages/theme-lab/run/ModelCalls";
import { RunHistory } from "../src/pages/RunHistory";
import { createQueryClient } from "../src/lib/queryClient";
import { codeLines } from "../src/lib/themeGraphView";
import { PanelHost } from "./PanelHost";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const app = (ui: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost>{ui}</PanelHost></MemoryRouter></QueryClientProvider>);
/** The text of the page; no dot and no arrow may be left in it. */
const text = () => {
  const t = document.body.textContent!;
  expect(t).not.toMatch(/ · | →|↗/);
  return t;
};
const ask = (over: object) => render(<AskCard response={{ answer_text: "Answer.", answered_at: "2026-12-31T10:15:00Z", ...over } as never} />);

describe("an Ask ARP answer names its source", () => {
  it("the holdings engine with its filters", () => {
    const portfolio = (security_filter: object, portfolio_filter: string[], holdings_as_of: string | null) =>
      ({ portfolio: { resolvable: true, vintage: { holdings_as_of }, spec: { security_filter, portfolio_filter }, result: null } });
    ask(portfolio({ gics_sector: "Energy" }, ["World"], "2026-12-01"));
    expect(text()).toBe("Answer.Filters: gics sector Energy\u2003portfolios WorldSource: holdings engine\u2003holdings as of 2026-12-01");
    cleanup();
    ask(portfolio({}, [], null));
    expect(text()).toBe("Answer.Filters: none\u2003portfolios allSource: holdings engine\u2003holdings as of —");
  });

  it("the Data Hub lists", () => {
    ask({ smart_search: { resolvable: true, filter: null, rows: [] } });
    expect(text()).toBe("Answer.Source: Data Hub lists\u20032026-12-31 10:15 UTC");
  });

  it("the run of a transition plan; the open items have a link only when there are some", () => {
    const plan = (open_review_items: number) => ({ transition_plan: { run_id: "r1", run_type: "transition", run_date: "2026-12-30T08:00:00Z", open_review_items, older_runs: [], figures: {} } });
    ask(plan(2));
    expect(text()).toContain("Open run r1\u2003Review the open itemsSource: run r1\u20032026-12-30");
    cleanup();
    ask(plan(0));
    expect(screen.queryByText("Review the open items")).toBeNull();
  });
});

it("Smart Search shows an issue's title without the API's dots, and links to where it is solved", () => {
  const issue = (ref: string, severity: string, source: string) => ({ ref, title: "Prices · feed_1", severity, detail: "Late", source, run_id: "r1" });
  render(<SmartSearchRows answer={{ filter: { target: "issues" }, rows: [issue("a", "block", "check"), issue("b", "warn", "feed")] } as never} />);
  expect(screen.getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["Prices\u2003feed_1BlockingLateReview", "Prices\u2003feed_1WarningLateFix"]);
  cleanup();
  const feed = (source_id: string, stale: boolean) => ({ feed: "prices", source_id, stale, last_load: null });
  render(<SmartSearchRows answer={{ filter: { target: "feeds" }, rows: [feed("a", true), feed("b", false)] } as never} />);
  expect(screen.getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["pricesa—BehindFeeds", "pricesb—CurrentFeeds"]);
});

it("the matched texts of a theme: only a web address is a link", () => {
  const hit = (content_hash: string, url: string) => ({ content_hash, url, title: `Text ${content_hash}`, keyword: "grid", snippet: "A new grid." });
  render(<ThemeEvidenceList evidence={[hit("1", "https://example.com/a"), hit("2", "file:///x")] as never} />);
  expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Text 1 grid\u2003A new grid.", "Text 2 grid\u2003A new grid."]);
  expect(screen.getAllByRole("link")).toHaveLength(1);
});

it("the checks of a value: blocking ones are counted only when there are some", () => {
  const step = (id: string, state: string) => ({ id, state, category: "UNIT", text: "Unit read", detail: "" });
  const head = (states: string[]) => { cleanup(); render(<CheckList steps={states.map((s, i) => step(String(i), s)) as never} />); return document.querySelector(".check-list-head")!.textContent; };
  expect(head(["pass"])).toBe("1 ✓\u20030 ⚠\u20031 check");
  expect(head(["pass", "warn", "block"])).toBe("1 ✓\u20031 ⚠\u20031 ✕\u20033 checks");
});

it("a review item: the company match of a found document, the period of a value", () => {
  render(<ReviewItemFields reviewKind="discovered_document" item={{ item_key: "k", name: "Acme", url: "https://example.com/a.pdf", company_match: "name_only" }} />);
  expect(text()).toContain("https://example.com/a.pdf\u2003company match: name only");
  cleanup();
  for (const [period_end, shown] of [["2025-12-31", "2025-12-31"], [null, "period unspecified"]]) {
    render(<ReviewItemFields item={{ item_key: "k", name: "Acme", field: { field_name: "Capex", value: 5, value_state: "found", unit: "EUR m", period_end } }} />);
    expect(text()).toContain(`5 EUR m\u2003${shown}`);
    cleanup();
  }
});

it("the codes of a theme's node", () => {
  const code = (over: object) => ({ scheme: "NACE", code: "27.1", label: null, match: "exact", status: "approved", ...over });
  expect(codeLines([code({ label: "Motors" }), code({ code: "28.1", match: "broader", status: "proposed" })] as never, [])).toEqual(["NACE 27.1\u2003Motors", "NACE 28.1 (broader) proposed"]);
});

it("Run History: batch, trial and failed companies stand beside the state and the progress", async () => {
  const run = (run_id: string, over: object) => ({ run_id, run_type: "extraction", status: "completed", created_at: "2026-12-30T10:00:00Z", updated_at: "2026-12-30T10:05:00Z", params: { schema_name: "S" },
    company_count: 3, completed_count: 2, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0, ...over });
  const runs = [run("a", { params: { schema_name: "S", batch: true, trial: true, schema_status: "draft" }, failed_count: 1 }), run("b", { company_count: 0 })];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => new Response(JSON.stringify(String(input instanceof Request ? input.url : input).includes("/api/runs") ? { runs } : {}), { headers: { "Content-Type": "application/json" } })));
  app(<RunHistory search="" />);
  await screen.findAllByText("S");
  const cells = (id: string) => [...document.querySelectorAll(`tr[data-run="${id}"] td`)].map((c) => c.textContent);
  expect(cells("a")[3]).toMatch(/\u2003batch/);
  expect(cells("a")[4]).toBe("2/3\u20031 failed");
  expect(cells("b")[4]).toBe("no items");
});

it("a research question lists its searches", () => {
  const question = { question: "Does X hold?", companies: ["Acme"], figures: [], plan: "", searches: ["one", "two"], counter_searches: ["not one", "not two"], filing_words: ["capex", "grid"] };
  const show = (q: object) => { cleanup(); app(<QuestionStep folder={{ folder_id: "f", steps: [{ step: "question", record: { content: q, version: 1 } }] } as never} canEdit={false} />); };
  show(question);
  for (const line of ["one\u2003two", "not one\u2003not two", "capex\u2003grid"]) expect(text()).toContain(line);
  show({ ...question, searches: [], counter_searches: [], filing_words: [] });
  expect(document.querySelectorAll("dt")).toHaveLength(1);
});

it("a revenue line has its amount and, where ARP knows it, its share", () => {
  const item = (name: string, share_pct: number | null) => ({ name, value: 40, unit: "USDm", share_pct });
  render(<RevenueBars axes={[{ axis: "segment", fy: 2025, items: [item("Steel mills", 40), item("Other", null)] }] as never} />);
  const [known, unknown] = [...document.querySelectorAll("li span.mono")].map((s) => s.textContent!);
  expect(known).toMatch(/^\S.*\u200340/);
  expect(unknown).not.toContain("\u2003");
});

it("the model calls of a run: tokens in and out, and which call failed", async () => {
  const call = (call_id: number, error: string | null) => ({ call_id, company_id: "c1", stage: "extract", model: "m", input_tokens: 10, output_tokens: 5, seconds: 1.5, created_at: "2026-12-31T10:00:00Z", error });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([call(1, null), call(2, "timeout")]), { headers: { "Content-Type": "application/json" } })));
  app(<ModelCalls run={{ run_id: "r1", rows: [{ company_id: "c1", name: "Acme" }] } as never} live={false} onClose={() => {}} />);
  await screen.findAllByText("Acme");
  expect([...document.querySelectorAll('td[data-label="Tokens"]')].map((c) => c.textContent)).toEqual(["10 in\u20035 out", "10 in\u20035 out failed"]);
});
