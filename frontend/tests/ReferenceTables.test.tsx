// The page Reference Tables (spec rule-core, slice 3): the list, the open table with its rows, and what is pasted from a spreadsheet.
import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ReferenceTables } from "../src/features/transition/tables/ReferenceTables";
import { cellsOf, pasted } from "../src/features/transition/tables/tables";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const GRID = { name: "Grid factors", key_name: "Country", value_kind: "number", unit: "tCO2e/MWh", rows: [{ key: "Germany", value: 0.4, source: "Factor list 2024, page 3" }] };

interface World { role: string; draft: unknown; released: unknown; rev: number; calls: { call: string; body: { rev?: number; body?: { rows: unknown[] } } }[]; refuse: [number, string] | null }

function stub(over: Partial<World> = {}): World {
  const w: World = { role: "analyst", draft: null, released: GRID, rev: 2, calls: [], refuse: null, ...over };
  const view = () => ({ table_id: "t1", rev: w.rev, released: w.released, draft: w.draft, used_by: ["ESG: Footprint"],
    versions: w.released ? [{ version: 1, body: w.released, released_by: "Alice", released_at: "2027-01-01T10:00:00Z" }] : [] });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const { pathname } = new URL(req ? req.url : String(input), "http://x");
    const method = req?.method ?? init?.method ?? "GET";
    if (pathname === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice" });
    const path = pathname.replace("/api/reference-tables", "");
    if (method === "GET" && !path) return json({ tables: [{ table_id: "t1", name: "Grid factors", key_name: "Country", value_kind: "number", unit: "tCO2e/MWh", version: w.released ? 1 : null, rows: 1, has_draft: !!w.draft }] });
    if (method === "GET") return json(view());
    const body = JSON.parse(req ? await req.clone().text() : String(init?.body));
    w.calls.push({ call: `${method} ${path}`, body });
    if (w.refuse) return json({ detail: w.refuse[1] }, w.refuse[0]);
    w.rev += 1;
    if (path.endsWith("/draft")) w.draft = body.body;
    if (path.endsWith("/release")) { w.released = w.draft; w.draft = null; }
    return json(view(), method === "POST" && !path ? 201 : 200);
  }));
  return w;
}

const mount = (...params: string[]) => mountIn(createQueryClient(), ...params);
const mountIn = (client: QueryClient, ...params: string[]) => render(<QueryClientProvider client={client}><MemoryRouter><ReferenceTables params={params} /></MemoryRouter></QueryClientProvider>);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const cell = (name: string) => screen.getByRole("textbox", { name }) as HTMLInputElement;
const type = (field: HTMLElement, value: string) => fireEvent.change(field, { target: { value } });

afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); window.location.hash = ""; });

describe("Reference Tables", () => {
  it("opens the first table with its rows, versions and readers", async () => {
    stub();
    mount();
    await waitFor(() => expect(cell("Country, row 1").value).toBe("Germany"));
    expect([cell("Value, row 1").value, cell("Source, row 1").value]).toEqual(["0.4", "Factor list 2024, page 3"]);
    expect(screen.getByText("Released, version 1")).toBeTruthy();
    expect(screen.getByText("ESG: Footprint")).toBeTruthy();
    expect((screen.getByLabelText("Key name") as HTMLInputElement).disabled).toBe(true); // fixed after the first release
    expect(button("Save draft").disabled).toBe(true);
  });

  it("saves a changed row and names the row the server refuses", async () => {
    const w = stub();
    mount("t1");
    await screen.findByRole("textbox", { name: "Country, row 1" });
    fireEvent.click(button("Add row"));
    expect(document.activeElement).toBe(cell("Country, row 2"));
    type(cell("Country, row 2"), "France");
    type(cell("Value, row 2"), "high");
    w.refuse = [422, "Row 2: the value is not a number."];
    fireEvent.click(button("Save draft"));
    expect(await screen.findByText("Row 2: the value is not a number.")).toBeTruthy();
    expect(cell("Value, row 2").value).toBe("high"); // what was typed stays
    w.refuse = null;
    type(cell("Value, row 2"), "0.05");
    fireEvent.click(button("Save draft"));
    expect(await screen.findByText("Draft of version 2. Formulas still read version 1.")).toBeTruthy();
    expect(w.calls.at(-1)).toMatchObject({ call: "PUT /t1/draft", body: { rev: 2, body: { rows: [{ key: "Germany", value: 0.4 }, { key: "France", value: 0.05, source: "" }] } } });
  });

  it("takes three columns pasted into a cell", async () => {
    stub();
    mount("t1");
    fireEvent.paste(await screen.findByRole("textbox", { name: "Country, row 1" }), { clipboardData: { getData: () => "Poland\t0.65\tList, page 6\r\nAustria\t0.11\tList, page 3\r\n" } });
    expect([cell("Country, row 1").value, cell("Value, row 2").value, cell("Source, row 2").value]).toEqual(["Poland", "0.11", "List, page 3"]);
  });

  it("adds what is pasted in the window below the filled rows, and opens a new table once it is saved", async () => {
    const w = stub({ released: null });
    mount("new");
    type(await screen.findByLabelText("Name"), "Water limit");
    type(screen.getByLabelText("Key name"), "Region");
    fireEvent.click(button("Paste from a spreadsheet"));
    type(within(screen.getByRole("dialog")).getByRole("textbox"), "Spain\t3\tPolicy, page 1");
    fireEvent.click(button("Add rows"));
    expect(cell("Region, row 1").value).toBe("Spain");
    expect(screen.queryByRole("textbox", { name: "Region, row 2" })).toBeNull();
    fireEvent.click(button("Save draft"));
    await waitFor(() => expect(window.location.hash).toBe("#/transition/tables/t1"));
    expect(w.calls[0]).toEqual({ call: "POST ", body: { name: "Water limit", key_name: "Region", value_kind: "number", unit: null, rows: [{ key: "Spain", value: 3, source: "Policy, page 1" }] } });
  });

  it("offers the newest version after a conflict", async () => {
    const w = stub({ refuse: [409, "Someone else changed this table. Load it again."] });
    mount("t1");
    type(await screen.findByRole("textbox", { name: "Value, row 1" }), "0.3");
    fireEvent.click(button("Save draft"));
    await screen.findByText("Someone else changed this table. Load it again.");
    Object.assign(w, { rev: 9, draft: { ...GRID, rows: [{ key: "Germany", value: 0.5, source: "s" }] } });
    fireEvent.click(button("Load it again"));
    await waitFor(() => expect(cell("Value, row 1").value).toBe("0.5"));
  });

  it("keeps what is typed when the table is loaded again with the draft of another person", async () => {
    const w = stub();
    const queryClient = createQueryClient();
    mountIn(queryClient, "t1");
    type(await screen.findByRole("textbox", { name: "Value, row 1" }), "0.3");
    Object.assign(w, { rev: 3, draft: { ...GRID, rows: [{ key: "Germany", value: 0.5, source: "s" }] } });
    await act(() => queryClient.refetchQueries());
    await screen.findByText("Draft of version 2. Formulas still read version 1.");
    expect(cell("Value, row 1").value).toBe("0.3");
    fireEvent.click(button("Save draft"));
    await waitFor(() => expect(w.calls.at(-1)?.body.rev).toBe(2)); // the rev it was typed on: the server refuses it
  });

  it("drops what is typed first, and the saved draft only after a question", async () => {
    const w = stub({ draft: { ...GRID, rows: [{ key: "Germany", value: 0.3, source: "s" }] } });
    mount("t1");
    type(await screen.findByRole("textbox", { name: "Value, row 1" }), "9");
    fireEvent.click(button("Discard"));
    expect(cell("Value, row 1").value).toBe("0.3");
    expect(w.calls).toEqual([]);
    fireEvent.click(button("Discard"));
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(cell("Value, row 1").value).toBe("0.4"));
    expect(w.calls).toEqual([{ call: "PUT /t1/draft", body: { rev: 2, body: null } }]);
  });

  it("shows a viewer the rows without anything to change", async () => {
    stub({ role: "viewer" });
    mount("t1");
    expect(await screen.findByRole("cell", { name: "Germany" })).toBeTruthy();
    for (const name of ["Save draft", "Add row", "Paste from a spreadsheet"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("link", { name: "New table" })).toBeNull();
  });

  it("finds a row of a long table and keeps it in view while it is edited", async () => {
    stub({ released: { ...GRID, rows: Array.from({ length: 30 }, (_, i) => ({ key: `Land ${i}`, value: i, source: "s" })) } });
    mount("t1");
    type(await screen.findByRole("searchbox", { name: "Search rows" }), "land 17");
    expect(screen.getAllByRole("textbox", { name: /^Country/ })).toHaveLength(1);
    type(cell("Country, row 18"), "Spain");
    expect(cell("Country, row 18").value).toBe("Spain");
    const paste = (text: string) => fireEvent.paste(cell("Value, row 18"), { clipboardData: { getData: () => text } });
    paste("71\n72\n73"); // rows 19 and 20 are not on screen
    expect(screen.getByText("Clear the search to paste more than one row.")).toBeTruthy();
    type(screen.getByRole("searchbox", { name: "Search rows" }), "");
    expect([cell("Value, row 18").value, cell("Value, row 19").value]).toEqual(["17", "18"]);
    paste("71\n72");
    expect([cell("Value, row 18").value, cell("Value, row 19").value]).toEqual(["71", "72"]);
  });
});

it("reads copied cells", () => {
  expect(cellsOf("just a word")).toBeNull();
  expect(cellsOf("a\tb")).toEqual([["a", "b"]]);
  expect(pasted([{ key: "k", value: "1", source: "s" }], [["2"], ["3"]], 0, 1, ["key", "value", "source"])).toEqual([{ key: "k", value: "2", source: "s" }, { key: "", value: "3", source: "" }]);
});
