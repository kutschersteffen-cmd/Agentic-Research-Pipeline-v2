// Ledger grid (spec desk-uploads-ledger, slice 4): fields by companies for one year, a status dot per value, the source in a panel.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as client from "../src/api/client";
import { ArgusLedger } from "../src/pages/ArgusLedger";
import { cellText } from "../src/lib/ledgerGrid";
import type { ItemContext, LedgerGrid } from "../src/types";

const cell = (field_id: string, status: LedgerGrid["cells"][number]["status"], value: LedgerGrid["cells"][number]["value"], unit: string | null = null) =>
  ({ company_id: "rwe", field_id, year: 2025, value, unit, status, run_id: "R2", item_key: `ik:${field_id}:2025-12-31` });

const GRID: LedgerGrid = {
  year: 2025, years: [2025, 2024], companies_total: 2,
  companies: [{ company_id: "rwe", name: "RWE" }, { company_id: "eon", name: "E.ON" }],
  fields: [{ field_id: "capex", name: "Total capex" }, { field_id: "coal", name: "Coal exit year" }],
  cells: [cell("capex", "approved", 11887, "EUR m"), cell("coal", "needs_you", null), { ...cell("capex", "not_disclosed", null), company_id: "eon" }],
};
const CONTEXT = { evidence: [{ quote: "Capex rose to EUR 11.9bn", title: "Annual report 2025", source_filename: "ar.pdf", page: 112 }] } as unknown as ItemContext;

let getGrid: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  getGrid = vi.spyOn(api, "getLedgerGrid").mockResolvedValue(GRID);
  vi.spyOn(api, "schemasOverview").mockResolvedValue([{ schema_id: "climate", name: "Climate" } as never]);
  vi.spyOn(api, "getSchema").mockResolvedValue({ fields: [{ field_id: "capex" }, { field_id: "coal" }] } as never);
  vi.spyOn(api, "getItemContext").mockResolvedValue(CONTEXT);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const open = async () => { render(<ArgusLedger companyId={null} />); return screen.findByRole("table"); };

describe("ledger grid", () => {
  it("shows the year, the companies as links, the values with their dots and the legend", async () => {
    const table = await open();
    expect(within(table).getByText("Values for 2025")).toBeTruthy();
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Field", "RWE", "E.ON"]);
    expect(within(table).getByRole("link", { name: "RWE" }).getAttribute("href")).toBe("#/argus/ledger/rwe");
    const row = within(table).getByRole("row", { name: /Total capex/ });
    expect([...row.children].map((c) => c.textContent)).toEqual(["Total capex", "11887 EUR m", "not disclosed"]);
    expect(within(row).getByRole("img", { name: "Approved" })).toBeTruthy();
    const coal = within(table).getByRole("row", { name: /Coal exit year/ });
    expect([...coal.children].map((c) => c.textContent)).toEqual(["Coal exit year", "not found", "—"]);
    expect(within(coal).getByRole("img", { name: "Needs you" })).toBeTruthy();
    expect([...screen.getByRole("list", { name: "Legend" }).children].map((li) => li.textContent?.trim())).toEqual(["Approved", "Needs you", "Calculated", "Not disclosed", "Unreviewed"]);
    expect(screen.getByText("— means this field was not extracted for that company yet.")).toBeTruthy();
    expect(getGrid).toHaveBeenCalledWith({ year: null, fields: null });
  });

  it("empties every cell that does not need the person when asked, and keeps the rows and columns", async () => {
    const table = await open();
    fireEvent.click(screen.getByRole("checkbox", { name: "Only what needs me" }));
    expect(within(table).queryByText("11887 EUR m")).toBeNull();
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(within(table).getByRole("img", { name: "Needs you" })).toBeTruthy();
    expect(within(table).queryAllByRole("img")).toHaveLength(1);
  });

  it("filters the company columns by name", async () => {
    const table = await open();
    fireEvent.change(screen.getByLabelText("Filter companies"), { target: { value: "e.o" } });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Field", "E.ON"]);
  });

  it("opens the source of a cell, closes it on Escape and gives the focus back", async () => {
    const table = await open();
    const capex = within(table).getByRole("button", { name: /11887 EUR m/ });
    fireEvent.click(capex);
    const panel = await screen.findByRole("complementary", { name: "Source" });
    expect(within(panel).getByText("RWE · Total capex")).toBeTruthy();
    expect(await within(panel).findByText("Capex rose to EUR 11.9bn")).toBeTruthy();
    expect(within(panel).getByText("Annual report 2025, page 112")).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Open the run" }).getAttribute("href")).toBe("#/argus/inspector/R2");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Source" })).toBeNull();
    expect(document.activeElement).toBe(capex);
  });

  it("links a cell that needs the person to its review and says when the source cannot be loaded", async () => {
    vi.spyOn(api, "getItemContext").mockRejectedValue(new Error("500"));
    const table = await open();
    fireEvent.click(within(table).getByRole("button", { name: /not found/ }));
    const panel = await screen.findByRole("complementary", { name: "Source" });
    expect(await within(panel).findByText("The source could not be loaded.")).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Open in Review" }).getAttribute("href")).toBe("#/argus/review/R2/ik%3Acoal%3A2025-12-31");
  });

  it("reads the fields of a chosen schema and sends them with the shown year; the CSV link follows", async () => {
    await open();
    fireEvent.change(screen.getByLabelText("What"), { target: { value: "climate" } });
    await waitFor(() => expect(getGrid).toHaveBeenLastCalledWith({ year: 2025, fields: ["capex", "coal"] }));
    expect(screen.getByRole("link", { name: "Download CSV" }).getAttribute("href")).toBe("/api/argus/ledger-grid.csv?year=2025&fields=capex,coal");
  });

  it("asks for another year when the Year select changes", async () => {
    await open();
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2024" } });
    await waitFor(() => expect(getGrid).toHaveBeenLastCalledWith({ year: 2024, fields: null }));
  });

  it("downloads the CSV through the signed-in fetch", async () => {
    const download = vi.spyOn(client, "downloadFile").mockResolvedValue();
    await open();
    fireEvent.click(screen.getByRole("link", { name: "Download CSV" }));
    expect(download).toHaveBeenCalledWith(expect.stringContaining("/api/argus/ledger-grid.csv?year=2025"), "company-ledger-2025.csv");
  });

  it("says how many companies are shown of how many, and what an empty ledger needs", async () => {
    getGrid.mockResolvedValueOnce({ ...GRID, companies_total: 205 });
    render(<ArgusLedger companyId={null} />);
    expect(await screen.findByText("Showing 200 of 205 companies. Filter or pick a schema to see the rest.")).toBeTruthy();
    cleanup();
    getGrid.mockResolvedValueOnce({ year: null, years: [], companies: [], companies_total: 0, fields: [], cells: [] });
    render(<ArgusLedger companyId={null} />);
    expect(await screen.findByText(/No extracted values yet/)).toBeTruthy();
    cleanup();
    getGrid.mockResolvedValue({ year: null, years: [], companies: [], companies_total: 0, fields: [], cells: [] });
    render(<ArgusLedger companyId={null} />);
    await screen.findByText(/No extracted values yet/);
    fireEvent.change(screen.getByLabelText("What"), { target: { value: "climate" } });
    expect(await screen.findByText(/No company has values for this schema yet/)).toBeTruthy();
  });

  it("keeps the head: Company ledger and the new help line", async () => {
    await open();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Company ledger");
    expect(screen.getByText("One year of extracted values across companies. Pick a company above for its history.")).toBeTruthy();
  });
});

describe("ledger grid helpers", () => {
  it("writes a cell as stored, with its unit", () => {
    expect(cellText(cell("x", "approved", true))).toBe("true");
    expect(cellText(cell("x", "approved", 0, "%"))).toBe("0 %");
    expect(cellText(cell("x", "unreviewed", null))).toBe("not found (unreviewed)");
    expect(cellText(cell("x", "unreviewed", 5, "%"))).toBe("5 %");
  });
});
