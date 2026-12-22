// @vitest-environment jsdom
// Load holdings (spec portfolios-workspace, slice 3): the intake form with legal entity and style, ESG file, what is loaded, monthly run.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const client = vi.hoisted(() => ({
  listPortfolios: vi.fn(), listHolders: vi.fn(), monthlyRunStatus: vi.fn(), runMonth: vi.fn(), uploadHoldings: vi.fn(), uploadEsg: vi.fn(),
  holdingsTemplateUrl: (kind: string, format: string) => `/template/${kind}.${format}`,
  esgTemplateUrl: (format: string) => `/template/esg.${format}`,
}));
const typed = vi.hoisted(() => ({ GET: vi.fn(), PATCH: vi.fn() }));
vi.mock("../src/api/client", () => ({ api: client }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));

import { LoadHoldingsPage } from "../src/features/data_hub/portfolios/LoadHoldingsPage";
import { askContext } from "../src/lib/askContext";

const holder = (id: string, over = {}) => ({ holder_id: id, name: id, kind: "portfolio", source: "file", as_of: "2026-09-30", age_days: 3, last_pull_at: null, last_error: null, stale: false, ...over });

beforeEach(() => {
  client.listPortfolios.mockResolvedValue([
    { portfolio_id: "P1", name: "Fund One", tags: ["entity:AM Deutschland GmbH", "style:passive"] }, { portfolio_id: "P2", name: "Fund Two", tags: [] },
  ]);
  client.listHolders.mockResolvedValue({ holders: [holder("P1", { name: "Fund One" }), holder("IDX", { kind: "index", stale: true })] });
  client.monthlyRunStatus.mockResolvedValue({ month: "2026-11", holdings: { P1: "ok" }, esg: { provider: "default", status: "missing" }, blocked_reasons: ["ESG data is missing"] });
  client.uploadHoldings.mockResolvedValue({ status: "written", revision: 4, rows: 41, unresolved: ["X"] });
  typed.GET.mockResolvedValue({ data: [{ portfolio_id: "P1", holdings: 3 }] });
  typed.PATCH.mockResolvedValue({ data: {} });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LoadHoldingsPage /></QueryClientProvider>);
const form = (heading: string) => within(screen.getByRole("heading", { name: heading }).closest("form")!);
const type = (label: string, value: string) => fireEvent.change(form("Holdings file").getByLabelText(label), { target: { value } });
// jsdom does not count the picked file for `required`, so a click on the button would not submit.
const submit = (heading: string) => fireEvent.submit(screen.getByRole("heading", { name: heading }).closest("form")!);
const file = new File(["x"], "p2.csv");

function fillAndUpload(holderId: string) {
  fireEvent.change(form("Holdings file").getByLabelText("File"), { target: { files: [file] } });
  type("Holder id", holderId);
  type("As of", "2026-10-31");
  submit("Holdings file");
}

describe("the holdings file", () => {
  it("loads the file, then stores legal entity and style (AC-29)", async () => {
    show();
    type("Legal entity", "AM Lux S.A.");
    type("Style", "active");
    fillAndUpload("P2");
    expect((await screen.findByText(/Revision 4 written \(41 rows\); 1 ISINs not in the security master/)).querySelector("a")!.getAttribute("href")).toBe("#/portfolios/P2");
    expect(client.uploadHoldings).toHaveBeenCalledWith({ file, holder_id: "P2", kind: "portfolio", as_of: "2026-10-31", provider: "default", decimal: ".", weight_unit: "percent", override_reason: undefined });
    expect(typed.PATCH).toHaveBeenCalledWith("/api/portfolio/portfolios/{portfolio_id}", { params: { path: { portfolio_id: "P2" } }, body: { legal_entity: "AM Lux S.A.", style: "active" } });
    await waitFor(() => expect(client.listPortfolios).toHaveBeenCalledTimes(2)); // the lists are read again
  });

  it("shows a known portfolio's own labels and leaves them alone", async () => {
    show();
    type("Holder id", "P1");
    await waitFor(() => expect((form("Holdings file").getByLabelText("Legal entity") as HTMLInputElement).value).toBe("AM Deutschland GmbH"));
    expect((form("Holdings file").getByLabelText("Style") as HTMLSelectElement).value).toBe("passive");
    fillAndUpload("P1");
    await screen.findByText(/Revision 4/);
    expect(typed.PATCH).not.toHaveBeenCalled();
  });

  it("names the wrong column and stores nothing (AC-30)", async () => {
    client.uploadHoldings.mockRejectedValue(new Error(`422: ${JSON.stringify({ message: "The file was not loaded", errors: [{ row: null, column: "Currency", message: "missing required column" }] })}`));
    show();
    type("Legal entity", "AM Lux S.A.");
    fillAndUpload("P2");
    expect((await form("Holdings file").findByRole("alert")).textContent).toContain("missing required column: Currency");
    expect(typed.PATCH).not.toHaveBeenCalled();
  });

  it("asks for a reason when the server wants one", async () => {
    client.uploadHoldings.mockRejectedValue(new Error("409: an override reason is needed"));
    show();
    fillAndUpload("P2");
    await form("Holdings file").findByRole("alert");
    expect(document.activeElement).toBe(form("Holdings file").getByLabelText("Override reason (optional)"));
  });

  it("says that the file is loaded when only the labels fail", async () => {
    typed.PATCH.mockResolvedValue({ error: "403: Requires role 'analyst'" });
    show();
    type("Style", "active");
    fillAndUpload("P2");
    expect((await form("Holdings file").findByRole("alert")).textContent).toContain("The holdings are loaded, but legal entity and style were not saved: 403");
  });
});

it("stores the month's ESG file", async () => {
  client.uploadEsg.mockResolvedValue({ status: "written", rows: 2538 });
  show();
  const esg = form("ESG file");
  fireEvent.change(esg.getByLabelText("File"), { target: { files: [file] } });
  fireEvent.change(esg.getByLabelText("Month"), { target: { value: "2026-11" } });
  submit("ESG file");
  expect(await screen.findByText("ESG data written (2538 companies)")).toBeTruthy();
  expect(client.uploadEsg).toHaveBeenCalledWith({ file, month: "2026-11", provider: "default" });
});

it("lists what is loaded, with the labels and the number of holdings of a portfolio", async () => {
  show();
  const table = within(screen.getByRole("heading", { name: "What is loaded" }).closest("section")!);
  await waitFor(() => expect(table.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([
    ["Fund One", "portfolio", "AM Deutschland GmbH", "Passive", "2026-09-30", "3 days", "3", "file", "–", "Current"],
    ["IDX", "index", "–", "–", "2026-09-30", "3 days", "–", "file", "–", "Stale"],
  ]));
});

it("shows why a month cannot run, and what a run did", async () => {
  client.runMonth.mockResolvedValue({ status: "blocked", blocked_reasons: ["ESG data is missing"], alerts: 0, triggers: 0 });
  show();
  expect(await screen.findByText("ESG data is missing")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Run now" }));
  expect(await screen.findByText(/^Month \d{4}-\d{2} is blocked$/)).toBeTruthy();
});

it("links the six templates and names the page Load holdings", () => {
  show();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Load holdings");
  const templates = within(screen.getByRole("heading", { name: "Templates" }).closest("section")!);
  expect(templates.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(
    ["/template/portfolio.csv", "/template/portfolio.xlsx", "/template/index.csv", "/template/index.xlsx", "/template/esg.csv", "/template/esg.xlsx"]);
});

it("names Portfolios as the page Ask is about", () => {
  expect(askContext("#/portfolio-monitoring/monitoring", "Portfolios").label).toBe("Portfolios");
});
