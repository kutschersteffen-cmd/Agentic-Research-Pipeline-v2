// The logo in front of a company's name (spec company-logos): initials, tile states, and when the API is asked.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { AnswerTable } from "../src/components/desk/AnswerTable";
import { CompanyLogo } from "../src/components/ui/CompanyLogo";
import { FigureTable } from "../src/features/data_hub/portfolios/FigureTable";
import { companyInitials } from "../src/lib/initials";
import { createQueryClient } from "../src/lib/queryClient";
import type { DeskRow } from "../src/types";

const IMAGE = "data:image/webp;base64,AAAA";
const near = new Map<Element, IntersectionObserverCallback>();
let asked: string[][];
let answer: (companies: string[]) => Response;
const logos = (found: Record<string, { image: string; wide: boolean }>) => new Response(JSON.stringify({ logos: found }), { headers: { "Content-Type": "application/json" } });

class Observer {
  tell: IntersectionObserverCallback;
  constructor(tell: IntersectionObserverCallback) { this.tell = tell; }
  observe(tile: Element) { near.set(tile, this.tell); }
  unobserve(tile: Element) { near.delete(tile); }
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  asked = [];
  answer = (companies) => logos(Object.fromEntries(companies.filter((c) => c !== "none").map((c) => [c, { image: IMAGE, wide: c === "wide" }])));
  vi.stubGlobal("IntersectionObserver", Observer);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const { companies } = await request.json() as { companies: string[] };
    asked.push(companies);
    return answer(companies);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const show = (ui: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{ui}</QueryClientProvider>);
const tiles = () => [...document.querySelectorAll<HTMLElement>(".ui-logo")];
/** The tiles come into view, or leave it; then every request of that moment is answered. */
const scroll = async (into: boolean, some = tiles()) => {
  await act(async () => { some.forEach((tile) => near.get(tile)?.([{ target: tile, isIntersecting: into } as unknown as IntersectionObserverEntry], {} as IntersectionObserver)); });
  await act(async () => { await vi.advanceTimersByTimeAsync(100); });
};

it("AC-35: initials leave out legal forms and fillers", () => {
  const names = ["Siemens AG", "Procter & Gamble Co", "A", "The Group", "3M Company", "Bank of America Corp.", "Total S.A.", "Amazon.com, Inc.", "Ørsted  A/S", ""];
  expect(names.map(companyInitials)).toEqual(["S", "PG", "A", "T", "3", "BA", "T", "A", "ØA", ""]);
});

it("a tile is empty until the answer, then shows the logo or the initials", async () => {
  show(<><CompanyLogo company="c1" name="Alpha Energy AG" /><CompanyLogo company="none" name="Gamma plc" /><CompanyLogo name="Beta Corp" /></>);
  expect(tiles().map((t) => t.textContent)).toEqual(["", "", "B"]); // no ref: the initials at once
  expect(asked).toEqual([]);
  await scroll(true);
  expect(asked).toEqual([["c1", "none"]]);
  expect(tiles()[0].querySelector("img")!.getAttribute("src")).toBe(IMAGE);
  expect(tiles().map((t) => t.textContent)).toEqual(["", "G", "B"]);
});

it("a wide logo stands only before a heading", async () => {
  show(<><CompanyLogo company="wide" name="Beta Holdings Inc" /><CompanyLogo company="wide" name="Beta Holdings Inc" size="page" /></>);
  await scroll(true);
  expect(asked).toEqual([["wide"]]);
  expect(tiles().map((t) => [t.textContent, !!t.querySelector("img")])).toEqual([["B", false], ["", true]]);
});

it("sends at most 100 companies in one request and asks for none twice", async () => {
  show(Array.from({ length: 130 }, (_, i) => <CompanyLogo key={i} company={`c${i}`} name="X" />));
  await scroll(true);
  expect(asked.map((a) => a.length)).toEqual([100, 30]);
  await scroll(false);
  await scroll(true);
  expect(asked).toHaveLength(2);
});

it("after a failed request the initials stay until the tile comes into view again", async () => {
  answer = () => new Response("{}", { status: 500 });
  show(<CompanyLogo company="c1" name="Alpha Energy AG" />);
  await scroll(true);
  expect(tiles()[0].textContent).toBe("AE");
  answer = (companies) => logos({ [companies[0]]: { image: IMAGE, wide: false } });
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  await scroll(false);
  expect(asked).toHaveLength(1);
  await scroll(true);
  expect(asked).toHaveLength(2);
  expect(tiles()[0].querySelector("img")).toBeTruthy();
});

it("AC-45: a row without a company keeps the space of the tile", () => {
  const rows = [{ key: "a", label: "Alpha", company: "c1" }, { key: "cash", label: "Cash EUR", company: undefined }];
  const { container } = show(<FigureTable name="Company" rows={rows} columns={[]} logoOf={(row) => row.company} />);
  expect(tiles()).toHaveLength(1);
  expect(container.querySelectorAll("td .ui-no-logo")).toHaveLength(1);
  expect([...container.querySelectorAll("td")].map((td) => td.textContent)).toEqual(["Alpha", "Cash EUR"]);
});

it("AC-51: an answer by company shows the logo of each company, or its initials", async () => {
  const row = (company_id: string | null, company_name: string) => ({ company_id, company_name, upload_id: null, status: "no_company" }) as unknown as DeskRow;
  const { container } = show(<AnswerTable rows={[row("c1", "Alpha Energy AG"), row("none", "Gamma plc"), row(null, "Beta Corp")]} sources={[]} picked={null} onPick={vi.fn()} onRetry={vi.fn()} onReport={vi.fn()} />);
  await scroll(true);
  expect(tiles().map((t) => [t.textContent, !!t.querySelector("img")])).toEqual([["", true], ["G", false], ["B", false]]);
  expect([...container.querySelectorAll("tbody .desk-name")].map((n) => n.textContent)).toEqual(["Alpha Energy AG", "Gamma plc", "Beta Corp"]);
});
