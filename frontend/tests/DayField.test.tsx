// Spec recheck-findings, slice 3: every date field of the app is the day field.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { BarrierFactForm } from "../src/components/BarrierFactForm";
import { DayField } from "../src/components/DayField";
import { setMe } from "../src/lib/auth";
import { Company } from "../src/pages/Company";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { RfpLibrary } from "../src/pages/RfpLibrary";

beforeEach(() => {
  setMe({ user_id: "u", name: "Ana", role: "approver", roles: [], entitled_sources: null, wall_id: null, approves_own: true } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); setMe(null); });

const field = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
const pick = (value: string) => fireEvent.change(document.querySelector(".day-native")!, { target: { value } });

it("is the only place with a date input (AC-35)", () => {
  const src = join(__dirname, "../src");
  const files = (readdirSync(src, { recursive: true }) as string[]).filter((f) => f.endsWith(".tsx"));
  const withDate = files.filter((f) => /\btype=("date"|'date'|\{[^}]*["'`]date["'`][^}]*\})/.test(readFileSync(join(src, f), "utf8")));
  expect(withDate.map((f) => f.replaceAll("\\", "/"))).toEqual(["components/DayField.tsx"]);
});

describe("a day field that saves by itself", () => {
  const saves = vi.fn();
  beforeEach(() => saves.mockReset());
  const show = (value = "2027-02-01") => render(<label>Due <DayField value={value} onSave={saves} /></label>);

  it("saves a picked day at once, and not again on leaving", () => {
    show();
    pick("2027-03-01");
    fireEvent.blur(field("Due"));
    expect(saves.mock.calls).toEqual([["2027-03-01"]]);
  });
  it("saves nothing when the day stays the same", () => {
    show();
    type("Due", "2027-02-01");
    fireEvent.blur(field("Due"));
    expect(field("Due").value).toBe("1 Feb 2027");
    expect(saves).not.toHaveBeenCalled();
  });
  it("tries again after a save that failed", () => {
    show();
    type("Due", "1 Mar 2027");
    fireEvent.blur(field("Due"));
    fireEvent.focus(field("Due"));
    fireEvent.blur(field("Due"));
    expect(saves).toHaveBeenCalledTimes(2);
  });
});

it("is disabled with its button (AC-41)", () => {
  render(<label>Due <DayField disabled value="2027-02-01" /></label>);
  expect(field("Due").disabled).toBe(true);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Choose a date" }).disabled).toBe(true);
});

it("counts a text that is no day as empty where nothing checks the form, and keeps the text", () => {
  const changes = vi.fn();
  function Page() {
    const [day, setDay] = useState("2026-11-30");
    return <label>Date <DayField noDayIsEmpty value={day} onChange={(next) => { changes(next); setDay(next); }} /></label>;
  }
  render(<Page />);
  type("Date", "31/12/2026");
  expect(changes.mock.calls).toEqual([[""]]);
  expect(field("Date").value).toBe("31/12/2026");
});

it("filters the facts of a company by a day, and by none when emptied (AC-39)", async () => {
  const asked: (string | null)[] = [];
  const company = { id: "c1", name: "Alpha", country: "US", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [], identifiers: [], fact_counts: {}, open_review_items: 0, documents: 0, runs: 0, holders: [], holders_available: false };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "http://localhost");
    if (url.pathname.endsWith("/facts")) asked.push(url.searchParams.get("period_end"));
    const body = url.pathname.endsWith("/transition") ? { in_scope: false, reason: "n/a" } : url.pathname.endsWith("/risk-factors") ? { risks: [] } : /\/(facts|simulated-esg)$/.test(url.pathname) ? [] : company;
    return Response.json(body);
  });
  render(<Company companyRef="c1" />);
  await screen.findByLabelText("Period end");
  await waitFor(() => expect(asked.at(-1)).toBeNull());
  type("Period end", "31 Dec 2024");
  await waitFor(() => expect(asked.at(-1)).toBe("2024-12-31"));
  const count = asked.length;
  type("Period end", "31 Dec 202"); // no day yet: the list stays as it is
  type("Period end", "");
  await waitFor(() => expect(asked.at(-1)).toBeNull());
  expect(asked).toHaveLength(count + 1);
});

it("sends the due date of a questionnaire as YYYY-MM-DD (AC-40)", async () => {
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([]);
  const create = vi.spyOn(api, "createRfpProject").mockResolvedValue({ id: 7 } as never);
  render(<RfpAnswers projectId={null} onOpen={() => {}} onSelection={() => {}} focusQuestion={null} />);
  fireEvent.change(await screen.findByLabelText("Investor's questionnaire"), { target: { files: [new File(["x"], "q.xlsx")] } });
  type("Investor", "Nordic");
  type("Due date (optional)", "31.12.2026");
  fireEvent.click(screen.getByRole("button", { name: "Draft the answers" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith(expect.any(File), "Nordic", "2026-12-31"));
});

it("sends the date of a library document and empties the field after the upload (AC-40, AC-51)", async () => {
  vi.spyOn(api, "listRfpLibrary").mockResolvedValue([]);
  vi.spyOn(api, "listRfpDocuments").mockResolvedValue([]);
  const upload = vi.spyOn(api, "uploadRfpDocument").mockResolvedValue({} as never);
  render(<RfpLibrary />);
  await screen.findByLabelText("Document date");
  type("Document date", "31 Dec 2026");
  type("Title", "Policy");
  fireEvent.submit(field("Title").closest("form")!);
  await waitFor(() => expect(field("Document date").value).toBe(""));
  expect(upload.mock.calls[0].slice(1, 3)).toEqual(["Policy", "2026-12-31"]);
});

it("asks for a fact of the type date with the day field (AC-52)", async () => {
  const add = vi.spyOn(api, "addBarrierFact").mockResolvedValue({ status: "approved" } as never);
  const fact = { id: "in_force", label: "In force since", definition: "", type: "date" as const, unit: null, allowed_values: null };
  render(<BarrierFactForm code="P1" region="EU" facts={[fact]} sources={[]} onAdded={() => {}} />);
  const value = within(screen.getByText("Value").closest("label")!).getByRole<HTMLInputElement>("textbox");
  expect(value.placeholder).toBe("Day month year");
  fireEvent.change(value, { target: { value: "1 January 2026" } });
  fireEvent.submit(value.closest("form")!);
  await waitFor(() => expect(add).toHaveBeenCalledWith("P1", "EU", expect.objectContaining({ fact: "in_force", value: "2026-01-01" })));
});
