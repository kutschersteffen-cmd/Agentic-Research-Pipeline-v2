// The side `Crate` of the Schema Workbench: every schema as a card and a holder with five of them (spec schema-crate).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { inHolder, type SchemaCard } from "../src/features/transition/workbench/crate";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";

vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role: "analyst" }),
}));

const none = { version: null, released: null, fields: null, numbers: null, groups: null, level_1: null, level_2: null, level_3: null, with_gaps: null };
const card = (id: string, name: string, over: Partial<SchemaCard> = {}): SchemaCard => ({
  id, name, kind: id, schema_id: id, group: "standard",
  version: 1, released: true, fields: 2, numbers: 1, groups: 0, level_1: 1, level_2: 0, level_3: 1, with_gaps: 0, ...over,
});
const CARDS = [
  card("sch_a", "Alpha"),
  card("sch_b", "Beta", { version: 4, released: false, fields: 60, level_1: 54, with_gaps: 1 }),
  card("sch_c", "Gamma"),
  card("sch_d", "Delta"),
  card("sch_risk", "Risk factors", { group: "domain", ...none }),
  card("sch_news", "News", { group: "research" }),
  card("theme_activity", "Theme activity values", { group: "rulebook", schema_id: null, ...none }),
];

let cards: SchemaCard[] | null; // null: the request fails
beforeEach(() => {
  cards = CARDS;
  vi.spyOn(api, "schemasOverview").mockResolvedValue([
    { schema_id: "sch_a", name: "Alpha", workspace: "Argus", latest_version: 1, latest_released_version: 1, state: "released", field_count: 1, field_names: ["Water use"], read_only: false },
    { schema_id: "sch_c", name: "Gamma", workspace: "Argus", latest_version: 1, latest_released_version: 1, state: "released", field_count: 1, field_names: ["Capex"], read_only: false },
  ] as never);
  vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "sch_a", name: "Alpha", version: 1, release_flag: true, fields: [] } as never);
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (request.url.endsWith("/schema-cards")) return cards ? json(cards) : json({ detail: "The database is away" }, 500);
    return json(request.url.endsWith("/versions") ? { versions: [] } : []);
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const { pathname, search } = useLocation();
  return <><output data-testid="address">{pathname + search}</output><WorkbenchScreen params={pathname.split("/").slice(3)} /></>;
}
const open = async (query = "") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/transition/workbench?list=crate${query}`]}><At /></MemoryRouter></QueryClientProvider>);
  if (cards) await screen.findByRole("region", { name: "Card holder" });
};
const holder = () => screen.getByRole("region", { name: "Card holder" });
const front = () => holder().querySelector<HTMLElement>('[data-depth="0"]')!;
/** The names in the holder, from the front card to the last one behind it. */
const held = () => [0, 1, 2, 3, 4].flatMap((depth) => holder().querySelector(`[data-depth="${depth}"]`)?.getAttribute("aria-label") ?? []);
const crate = () => within(screen.getByRole("region", { name: "Schema crate" })).queryAllByRole("button");
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const find = (text: string) => fireEvent.change(screen.getByLabelText("Find a schema"), { target: { value: text } });

it("shows the first card in front with four behind it, and turns in both directions", async () => { // AC-7, AC-8, AC-9
  await open();
  expect(held()).toEqual(["Alpha", "Beta", "Gamma", "Delta", "Risk factors"]);
  press("Next card");
  expect(held()[0]).toBe("Beta");
  expect(within(holder()).getByText("2 of 7")).toBeTruthy();
  expect(crate().filter((c) => c.getAttribute("aria-pressed") === "true").map((c) => c.querySelector("strong")!.textContent)).toEqual(["Beta"]);
  press("Previous card");
  press("Previous card");
  expect(within(holder()).getByText("7 of 7")).toBeTruthy();
  expect(held()).toEqual(["Theme activity values", "Alpha", "Beta", "Gamma", "Delta"]);
});

it("holds the card that leaves only when there are more cards than places", () => {
  expect(inHolder(CARDS, 0).map(({ depth }) => depth)).toEqual([-1, 0, 1, 2, 3, 4]);
  expect(inHolder(CARDS.slice(0, 5), 4).map((h) => `${h.depth} ${h.card.name}`)).toEqual(["0 Risk factors", "1 Alpha", "2 Beta", "3 Gamma", "4 Delta"]);
  expect(inHolder(CARDS.slice(0, 1), 0)).toHaveLength(1);
});

it("keeps the group and the card in the address", async () => { // AC-10
  await open("&card=sch_c");
  expect(held()[0]).toBe("Gamma");
  fireEvent.click(within(screen.getByRole("group", { name: "Group" })).getByRole("button", { name: /^Research & news/ }));
  expect(held()).toEqual(["News"]);
  expect(screen.getByText("1 shown")).toBeTruthy();
  expect(new URLSearchParams(screen.getByTestId("address").textContent!.split("?")[1]).get("group")).toBe("research");
});

it("brings a card from behind to the front, with the focus and its card in the crate in view", async () => { // AC-11
  await open();
  const box = document.querySelector<HTMLElement>(".crate-window")!;
  Object.defineProperty(box, "clientHeight", { value: 300 });
  Object.defineProperty(crate()[3], "offsetTop", { value: 700 });
  Object.defineProperty(crate()[3], "offsetHeight", { value: 180 });
  fireEvent.click(within(holder()).getByRole("button", { name: /^Delta/ }));
  expect(front().getAttribute("aria-label")).toBe("Delta");
  expect(document.activeElement).toBe(front());
  expect(box.scrollTop).toBe(700 + 180 + 16 - 300);
});

it("keeps the technical id on the front card of the holder, not on the cards of the crate (ten-small-ux-findings AC-77)", async () => {
  await open();
  expect(front().textContent).toContain("sch_a");
  expect(crate().map((c) => c.textContent).some((t) => t!.includes("sch_"))).toBe(false);
  find("sch_c");
  expect(crate().map((c) => c.querySelector("strong")!.textContent)).toEqual(["Gamma"]); // the search still finds it by its id
});

it("searches names and technical ids; the numbers on the chips stay", async () => { // AC-13, AC-14, AC-15
  await open();
  const chips = () => within(screen.getByRole("group", { name: "Group" })).getAllByRole("button").map((b) => b.textContent);
  const all = ["All 7", "Standard schemas 4", "Domain modules 1", "Research & news 1", "Rule book & Theme Lab 1"]; // no `Own schemas` without one
  expect(chips()).toEqual(all);
  find("H_D");
  expect(crate()).toHaveLength(1);
  expect(held()).toEqual(["Delta"]);
  expect(chips()).toEqual(all);
  find("zzqx");
  expect(screen.getByText("No match")).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Card holder" })).toBeNull();
});

it.each([
  ["sch_risk", "Not in the register yet."], // AC-16
  ["theme_activity", "Theme Lab makes one schema per theme from this list."], // AC-17
])("says why the card %s has no numbers", async (id, text) => {
  await open(`&card=${id}`);
  expect(within(front()).getByText(text)).toBeTruthy();
  expect(within(front()).queryByRole("link")).toBeNull();
  expect(front().textContent).not.toMatch(/Level|numbers/);
});

it("shows levels, state and gaps on the front card", async () => { // AC-18
  await open("&card=sch_b");
  for (const text of ["Level 1, 54 fields", "Draft\u2003v4", "1 field has gaps"]) expect(front().textContent).toContain(text);
  expect(within(front()).getByRole("link", { name: "Open schema" }).getAttribute("href")).toBe("#/transition/workbench/sch_b");
  press("Next card");
  expect(front().textContent).toContain("Released\u2003v1");
  expect(front().textContent).not.toContain("gaps");
});

it("says when the cards cannot be loaded", async () => { // AC-19
  cards = null;
  await open();
  expect((await screen.findByRole("alert")).textContent).toMatch(/The schemas could not be loaded.*The database is away/);
});

it("leaves the other sides as they are", async () => { // AC-23
  await open();
  const bar = within(screen.getByRole("navigation", { name: "List" })).getAllByRole("link");
  expect(bar.map((a) => [a.textContent, a.getAttribute("aria-current")])).toEqual([["Schemas", null], ["Crate", "page"], ["Taxonomies", null], ["Template", null]]);
  cleanup();
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/transition/workbench?list=schemas"]}><At /></MemoryRouter></QueryClientProvider>);
  const list = await screen.findByRole("region", { name: "Schemas" });
  await waitFor(() => expect(within(list).getAllByRole("row")).toHaveLength(3));
  find("water");
  expect(within(list).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual([expect.stringContaining("Alpha")]);
});
