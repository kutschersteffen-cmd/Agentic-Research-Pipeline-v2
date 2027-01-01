// Spec engagement-desk, slice 3: what the widgets show, and the board on Reports > Figures and on Companies against a stubbed API.
import { THEMES } from "../src/features/stewardiq/desk/engagementList";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { SettingsPage } from "../src/features/stewardiq/desk/SettingsPage";
import { CompaniesPage } from "../src/features/stewardiq/desk/CompaniesPage";
import { EmissionsBands } from "../src/features/stewardiq/desk/figures/EmissionsBands";
import { bandsOf, contentOf, coveredFrom, keyFigures, tableOf, targetOfMonths, type Shown } from "../src/features/stewardiq/desk/figures/content";
import { WidgetChart } from "../src/components/charts/widget/WidgetChart";
import { FiguresPage, figureYears } from "../src/features/stewardiq/desk/figures/FiguresPage";
import { engagement, figuresOf } from "./engagementFigures.fixture";
import { PanelHost } from "./PanelHost";
import { pickIn } from "./pick";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const NOW = new Date("2026-05-20T00:00:00Z");
const shownOf = (...years: number[]): Shown => ({ years: years.map((y) => figuresOf(y)), counts: "engagements" });
const rowsOf = (kind: Parameters<typeof contentOf>[0], shown: Shown) =>
  Object.fromEntries(contentOf(kind, shown, NOW).figure.rows.map((r) => [r.label, r.values]));

describe("the figures", () => {
  it("counts an engagement from the month of its answer on, and leaves the months to come empty", () => {
    const past = contentOf("trend", { ...shownOf(2025), before: figuresOf(2024, { engagements: [engagement("x", { answered_on: "2024-01-03" })] }) }, NOW).figure;
    expect(past.series.map((s) => s.name)).toEqual(["2024", "2025"]);
    expect(past.rows.map((r) => r.values[1])).toEqual([0, 1, 1, 1, 3, 3, 3, 3, 3, 3, 3, 3]);
    expect(contentOf("trend", shownOf(2026), NOW).figure.rows.map((r) => r.values.at(-1)).slice(3, 7)).toEqual([1, 3, null, null]);
    expect(tableOf(contentOf("trend", shownOf(2026), NOW)).rows).toHaveLength(5);
  });

  it("draws the target path from quarter end to quarter end on an axis up to 100 %", () => {
    const months = targetOfMonths([5, 20, 45, 50], 2025);
    expect([2, 5, 8, 11].map((m) => months[m])).toEqual([5, 20, 45, 50]);
    expect(months[3]).toBeGreaterThan(5);
    const { figure } = contentOf("emissions", shownOf(2025), NOW);
    expect([figure.max, figure.format(figure.max!)]).toEqual([100, "100 %"]);
    expect(contentOf("emissions", { ...shownOf(2025), years: [figuresOf(2025, { target: null })] }, NOW).figure.series).toHaveLength(1);
  });

  it("gives each covered company a band on top of the earlier ones", () => {
    expect(bandsOf(figuresOf(2025).emissions!).map((b) => [b.company.name, b.from, b.to])).toEqual([["Company a", 0, 30], ["Company b", 30, 40]]);
  });

  it("says which compared years have no holdings", () => {
    const empty = figuresOf(2024);
    empty.emissions!.points.forEach((p) => { p.covered_pct = null; });
    expect(contentOf("emissions", { years: [figuresOf(2025), empty], counts: "engagements" }, NOW).note).toBe("No holdings are stored for 2024.");
  });

  it("draws no band before the first holdings of the year, and says so", async () => {
    const late = figuresOf(2025);
    late.emissions!.points.slice(0, 5).forEach((p) => { p.covered_pct = null; });
    expect(coveredFrom(late.emissions)).toBe("2025-06-30");
    expect(coveredFrom(figuresOf(2025).emissions)).toBeUndefined();
    expect(contentOf("emissions", { years: [late], counts: "engagements" }, NOW).note).toBe("Holdings are stored from Jun 2025 on.");
    const left = (year: typeof late) => {
      const { container } = render(<EmissionsBands emissions={year.emissions!} target={[5, 20, 45, 50]} year={2025} width={600} values title="Emissions" />);
      const xs = Array.from(container.querySelectorAll("rect[data-tip]")).map((b) => Number(b.getAttribute("x")));
      const label = Number(screen.getByText("Target 5 %").getAttribute("y"));
      cleanup();
      return { xs, label };
    };
    const [all, clipped] = [left(figuresOf(2025)), left(late)];
    expect(clipped.xs[0]).toBeGreaterThan(all.xs[0]);
    expect(clipped.xs[0]).toBe(clipped.xs[1]);
    expect(all.label).toBeLessThan(clipped.label); // above the bands that start in February
  });

  it("splits by sector and theme, and compares years", () => {
    expect(rowsOf("by_sector", shownOf(2025))).toEqual({ Materials: [2], Energy: [1] });
    expect(rowsOf("by_theme", shownOf(2025, 2024))).toEqual({ Transition: [2, 2], AI: [1, 1] });
    expect(rowsOf("by_theme", { ...shownOf(2025), counts: "list" })).toEqual({ Transition: [2, 1], AI: [1, 0] });
    expect(rowsOf("by_theme", { ...shownOf(2025), themes: { ...THEMES, ai: "Use of AI" } })).toEqual({ Transition: [2], "Use of AI": [1] });
  });

  it("counts steps only for engagements with a goal, and contacts without notes and filings", () => {
    expect(rowsOf("steps", shownOf(2025))).toEqual({ "Goal set": [2], Contacted: [2], Acknowledged: [2], Promised: [1], Delivered: [1] });
    expect(Object.values(rowsOf("contacts", shownOf(2025))).flat().reduce((a, b) => a! + b!, 0)).toBe(7);
  });

  it("puts the four key figures together, without emissions for a user who may not see holdings", () => {
    expect(keyFigures(figuresOf(2025)).map((k) => k.value)).toEqual(["3", "2 of 3", "40 %", "1"]);
    expect(keyFigures(figuresOf(2025, { emissions: null })).map((k) => k.name)).toEqual(["Engagements", "Engagement list", "Goals reached"]);
  });

  // spec engagement-votes-targets, AC-31 to 34
  it("says how far the engagements are from the target of the year", () => {
    const first = (year: number, total: number) => { const [k] = keyFigures(figuresOf(year, { targets: { version: 1, total, themes: {} } }), NOW); return [k.value, k.hint]; };
    expect(first(2026, 7)).toEqual(["3 of 7", "with 3 companies, 4 to go until the end of the year"]);
    expect(first(2026, 3)).toEqual(["3 of 3", "with 3 companies, target reached"]);
    expect(first(2025, 7)).toEqual(["3 of 7", "with 3 companies, 4 below the target"]);
  });

  // spec nine-medium-ux-findings, AC-48 to AC-52, AC-90
  it("names the open engagements, and says so when there is no engagement list", () => {
    const hint = (year: number, over: Parameters<typeof figuresOf>[1]) => keyFigures(figuresOf(year, over), NOW).map((k) => [k.value, k.hint]);
    const none = { engagements: [], open: 2 };
    expect(hint(2026, none)[0]).toEqual(["0", "answered, 2 open"]);
    expect(hint(2026, { ...none, targets: { version: 1, total: 400, themes: {} } })[0]).toEqual(["0 of 400", "answered, 2 open, 400 to go until the end of the year"]);
    expect(hint(2026, { open: 2 })[0]).toEqual(["3", "with 3 companies, 2 open"]);
    expect(hint(2026, {})[0]).toEqual(["3", "with 3 companies"]);
    expect(hint(2025, { engagements: [], open: 0 })[0]).toEqual(["0", "with 0 companies"]);
    expect(hint(2026, { list: [] })[1]).toEqual(["–", "No engagement list for 2026 yet"]);
    expect(hint(2026, {})[1]).toEqual(["2 of 3", "engaged in 2026"]);
  });

  it("draws the targets of the engagements, but none for the list and none while years are compared", () => {
    const aimed = { ...shownOf(2026), years: [figuresOf(2026, { targets: { version: 1, total: 15, themes: { transition: 8, nature: 2 } } })] };
    const trend = contentOf("trend", aimed, NOW).figure;
    expect(trend.series.at(-1)).toMatchObject({ name: "Target", dashed: true });
    expect([trend.max, trend.rows.at(-1)!.values]).toEqual([15, [null, 15]]);
    expect(tableOf(contentOf("trend", aimed, NOW)).rows).toHaveLength(5);
    const byTheme = contentOf("by_theme", aimed, NOW);
    expect(tableOf(byTheme).rows.map((r) => r.cells)).toEqual([["Transition", "2 of 8"], ["AI", "1"], ["Nature", "0 of 2"]]);
    const { container } = render(<WidgetChart type="ranking" figure={byTheme.figure} />);
    expect(Array.from(container.querySelectorAll("text")).map((t) => t.textContent)).toEqual(expect.arrayContaining(["2 of 8", "0 of 2"]));
    cleanup();
    for (const other of [{ ...aimed, counts: "list" as const }, { ...aimed, years: [...aimed.years, figuresOf(2025)] }]) {
      expect(contentOf("by_theme", other, NOW).figure.rows.every((r) => r.target === undefined)).toBe(true);
    }
    expect(contentOf("trend", { ...aimed, years: [...aimed.years, figuresOf(2025)] }, NOW).figure.series.some((x) => x.dashed)).toBe(false);
  });

  it("offers every year since the first one", () => {
    expect(figureYears([], 2024).at(-1)).toBe(2024);
    expect(figureYears([2023], 2025)).toContain(2023);
  });
});

const YEAR = new Date().getUTCFullYear();
const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
let sent: [string, string, Record<string, unknown> | null][];
let saved: Record<string, unknown>[];
let hidden: boolean;

beforeEach(() => {
  [sent, saved, hidden] = [[], [], false];
  Element.prototype.scrollIntoView = vi.fn();
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  setMe({ user_id: "u", name: "u", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const path = new URL(request.url).pathname.replace("/api/engagement/desk", "");
    if (request.method !== "GET") {
      const body = request.method === "DELETE" ? null : await request.json();
      sent.push([request.method, path, body]);
      if (path.endsWith("/target")) return json({ detail: "Someone else changed this. Reload and try again." }, 409);
      if (request.method === "DELETE") { saved = []; return json(null, 204); }
      saved = [{ ...body, id: "d1", version: saved.length + 1 }];
      return json(saved[0], request.method === "POST" ? 201 : 200);
    }
    if (path === "/dashboards") return json(saved);
    if (path === "/lists") return json({ years: [] });
    if (path.startsWith("/lists/")) return json({ year: YEAR, version: 1, holdings_as_of: `${YEAR}-01-02`, held_companies: 3, companies: [], history: [] });
    if (path.startsWith("/figures/")) return json(figuresOf(Number(path.split("/")[2]), hidden ? { emissions: null } : { simulated: true }));
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const Figures = () => <FiguresPage view={useParams().view} />;
const open = (path: string) => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[path]}>
      <PanelHost><Routes>
        <Route path="/stewardiq/reports/figures/:view?" element={<Figures />} />
        <Route path="/stewardiq/settings/targets" element={<SettingsPage tab="targets" />} />
        <Route path="/stewardiq/companies" element={<CompaniesPage />} />
      </Routes></PanelHost>
    </MemoryRouter>
  </QueryClientProvider>,
);
const REPORT = "/stewardiq/reports/figures";
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const titles = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
const widget = (name: string) => within(screen.getByRole("region", { name }));
const choose = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("the board", () => {
  it("opens with the overview, and shows a widget as a table", async () => {
    open(REPORT);
    await screen.findByRole("heading", { name: "By theme" });
    expect(titles()).toEqual(expect.arrayContaining(["Key figures", "Engagements in the year", "Financed emissions under Transition engagement", "By sector", "By region", "By theme"]));
    expect(screen.getByText("Some entries are example data.")).toBeTruthy();
    fireEvent.click(widget("By sector").getByRole("button", { name: "Table" }));
    expect(widget("By sector").getAllByRole("row").map((r) => r.textContent)).toEqual(["SectorEngagements", "Materials2", "Energy1"]);
  });

  it("adds a widget, saves the dashboard under a name, opens it again and removes it", async () => {
    open(REPORT);
    await screen.findByRole("heading", { name: "By theme" });
    press("Add widget");
    fireEvent.click(screen.getAllByRole("button", { name: /^Add (?!widget)/ }).at(-1)!);
    choose("Title", "My widget");
    press("Save");
    choose("Name", "Overview");
    expect(screen.getByRole("alert").textContent).toBe("A dashboard with this name exists.");
    choose("Name", "Mine");
    press("Save dashboard");
    await waitFor(() => expect(screen.getByLabelText("Dashboard").textContent).toBe("Mine"));
    const [method, path, body] = sent[0];
    expect([method, path, body!.title]).toEqual(["POST", "/dashboards", "Mine"]);
    expect((body!.widgets as { title: string }[]).at(-1)!.title).toBe("My widget");
    cleanup();
    open(`${REPORT}?dashboard=d1`);
    await screen.findByRole("heading", { name: "My widget" });
    press("Save");
    press("Remove this dashboard");
    press("Remove");
    await waitFor(() => expect(sent.at(-1)!.slice(0, 2)).toEqual(["DELETE", "/dashboards/d1"]));
    await waitFor(() => expect(titles()).not.toContain("My widget"));
  });

  it("asks before unsaved changes are left", async () => {
    open(REPORT);
    await screen.findByRole("heading", { name: "By theme" });
    fireEvent.click(widget("By sector").getByRole("button", { name: "Edit" }));
    press("Remove widget");
    expect(titles()).not.toContain("By sector");
    await pickIn(screen.getByLabelText("Dashboard"), "Transition and emissions");
    press("Open without saving");
    await screen.findByRole("heading", { name: "Financed emissions by sector" });
  });

  it("shows what stands behind a mark, and keeps a refused target on the page", async () => {
    open(REPORT);
    await screen.findByRole("heading", { name: "By theme" });
    fireEvent.click(widget("By theme").getByRole("button", { name: /^AI/ }));
    const panel = within(screen.getByRole("complementary", { name: "Context" }));
    expect(panel.getAllByRole("link").map((a) => a.textContent)).toEqual(["Company c"]);
    fireEvent.click(widget("Financed emissions under Transition engagement").getByRole("button", { name: "Edit" }));
    choose("June", "60");
    expect(screen.getByRole("alert").textContent).toBe("Each number is at least the one before.");
    choose("June", "30");
    press("Save target for everyone");
    expect((await screen.findByRole("alert")).textContent).toContain("Someone else changed this");
    expect(sent[0]).toEqual(["PUT", `/figures/${YEAR}/target`, { target: [5, 30, 45, 50], version: 1 }]);
  });

  it("hides the emissions from a user who may not see holdings", async () => {
    hidden = true;
    open(REPORT);
    await screen.findByRole("heading", { name: "By theme" });
    expect(titles()).not.toContain("Financed emissions under Transition engagement");
    expect(screen.getAllByText("You may not see holdings.").length).toBeGreaterThan(0);
  });

  it("lists the companies behind the financed emissions", async () => {
    open(`${REPORT}/companies?year=${YEAR}&from=companies`);
    expect(await screen.findByText("400 t of 1 kt CO2e are under Transition engagement, 40 %.")).toBeTruthy();
    expect(screen.getByRole("link", { name: `Charts ${YEAR}` })).toBeTruthy();
    expect(screen.getByText(/1 held company has no emission value and is left out/)).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(4);
  });

  // spec engagement-votes-targets, AC-36 and 37
  it("filters the companies without a Transition engagement and starts one", async () => {
    open(`${REPORT}/companies?year=${YEAR}`);
    fireEvent.click(await screen.findByRole("button", { name: "Not yet, 1" }));
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Start engagement with Company z" }).getAttribute("href")).toBe("#/engagements/new?company=c-z&theme=transition");
    cleanup();
    setMe({ user_id: "v", name: "v", role: "viewer", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
    open(`${REPORT}/companies?year=${YEAR}`);
    expect(await screen.findByText("Not yet")).toBeTruthy();
    expect(screen.queryByText("Start engagement")).toBeNull();
  });

  // AC-35
  it("stores the targets of a year from the settings", async () => {
    open("/stewardiq/settings/targets");
    const total = await screen.findByLabelText("Target, All engagements");
    const save = screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect([save.disabled, total.closest("tr")!.textContent]).toEqual([true, "All engagements3"]);
    choose("Target, All engagements", "15");
    choose("Target, Transition", "8");
    press("Save");
    await waitFor(() => expect(sent).toHaveLength(1));
    const [method, path, body] = sent[0];
    expect([method, path, body!.version, body!.total]).toEqual(["PUT", `/figures/${YEAR}/targets`, 0, 15]);
    expect(body!.themes).toMatchObject({ transition: 8, ai: null });
    choose("Year", String(YEAR - 1));
    expect(await screen.findByText(`Target ${YEAR - 1}`)).toBeTruthy();
  });

  it("shows the list of Companies as charts, and goes back to the list", async () => {
    open("/stewardiq/companies");
    fireEvent.click(await screen.findByRole("button", { name: "Charts" }));
    await screen.findByRole("heading", { name: "By theme" }, { timeout: 4000 });
    expect(titles()).toEqual(["Engagements in the year", "Financed emissions under Transition engagement", "By sector", "By region", "By theme"]);
    expect(widget("By theme").getAllByText("Not yet").length).toBeGreaterThan(0);
    press("List");
    await waitFor(() => expect(screen.queryByRole("heading", { name: "By theme" })).toBeNull());
  });
});

it("says after 30 s that saving the target got no answer, and keeps what was typed (spec recheck-findings, AC-13)", async () => {
  open(REPORT);
  await screen.findByRole("heading", { name: "By theme" });
  fireEvent.click(widget("Financed emissions under Transition engagement").getByRole("button", { name: "Edit" }));
  choose("June", "30");
  answerWrites(/target$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Save target for everyone" }));
  expect((screen.getByLabelText("June") as HTMLInputElement).value).toBe("30");
});
