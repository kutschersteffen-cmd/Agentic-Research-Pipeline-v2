// The waterfall chart of the shared widget set (spec chart-reading-aid-flow-waterfall, slice 2).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { WaterfallWidget } from "../src/components/charts/widget/Waterfall";
import { axis, bars, csvOf, type Fall } from "../src/components/charts/widget/fall";
import { CalculationStep } from "../src/features/rd_lab/research/CalculationStep";
import type { FolderView } from "../src/features/rd_lab/research/contents";

afterEach(cleanup);

const say = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });
const COPPER: Fall = { start: ["2024", 100], steps: [["Copper", -20], ["Price", 5]], end: ["2025", 85] };
const draw = (fall: Fall, title = "What moved it") => render(<WaterfallWidget title={title} fall={fall} say={say} />);
const tipOf = (name: string) => screen.getByRole("img", { name: new RegExp(`^${name}`) }).querySelector("[data-tip]")?.getAttribute("data-tip");

describe("Waterfall in a narrow place", () => {
  it("draws one row per bar, with the name on as many lines as it needs (AC-24)", () => {
    class Watcher { observe() {} disconnect() {} }
    vi.stubGlobal("ResizeObserver", Watcher);
    const place = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 300 } as DOMRect);
    const name = "Tariffs on imported steel and aluminium components, Supercalifragilisticexpialidocious";
    draw({ start: ["Value today", 52400], steps: [[name, -640], ["Carbon price", 310]], end: ["With these risks", 52070] });
    const bar = screen.getByRole("img", { name: new RegExp(`^${name}`) });
    expect(bar.querySelectorAll("text").length).toBeGreaterThan(3); // the name, then the number
    expect(screen.getAllByRole("img")).toHaveLength(4);
    place.mockRestore();
    vi.unstubAllGlobals();
  });
});

describe("Waterfall", () => {
  it("writes start, steps and end with signs (AC-13)", () => {
    draw(COPPER);
    const svg = screen.getByRole("group", { name: "What moved it" });
    expect(["100", "−20", "+5", "85"].every((t) => within(svg).getAllByText(t).length > 0)).toBe(true);
  });

  it("gives a step its tip, with the levels it runs between (AC-14)", () => {
    draw(COPPER);
    expect(tipOf("Copper")).toBe("Copper\n−20\nfrom 100 to 80");
    expect(screen.getByRole("img", { name: "Copper, −20, from 100 to 80" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "2024, 100" }).getAttribute("tabindex")).toBe("0");
  });

  it("shows the tip when a bar gets the keyboard focus (AC-14)", () => {
    draw(COPPER);
    fireEvent.focus(screen.getByRole("img", { name: "Copper, −20, from 100 to 80" }));
    expect(document.querySelector(".wg-tip")?.textContent).toBe("Copper\n−20\nfrom 100 to 80");
  });

  it("starts at zero when the levels are far apart (AC-15)", () => {
    draw({ start: ["a", 100], steps: [["b", -50]], end: ["c", 50] });
    expect(screen.queryByText(/The axis starts at/)).toBeNull();
  });

  it("starts higher and says so when the levels are close (AC-16)", () => {
    const fall: Fall = { start: ["a", 100], steps: [["b", -10]], end: ["c", 90] };
    const { marks, cut } = axis(bars(fall));
    expect(cut).toBe(true);
    expect(marks[0]).toBeGreaterThan(0);
    expect(marks[0]).toBeLessThanOrEqual(90);
    draw(fall);
    expect(screen.getByText(`The axis starts at ${marks[0]}, not at zero.`)).toBeTruthy();
  });

  it("takes in a negative level and writes it with a minus (AC-17)", () => {
    const fall: Fall = { start: ["a", 20], steps: [["b", -30]], end: ["c", -10] };
    expect(axis(bars(fall)).marks[0]).toBeLessThanOrEqual(-10);
    draw(fall);
    expect(screen.getAllByText("−10").length).toBeGreaterThan(0);
  });

  it("shows the table, with no change on the first and last row (AC-18)", () => {
    draw(COPPER);
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(rows).toEqual([["2024", "", "100"], ["Copper", "−20", "80"], ["Price", "+5", "85"], ["2025", "", "85"]]);
  });

  it("exports the numbers as stored (AC-19)", () => {
    expect(csvOf(bars(COPPER))).toBe("Step,Change,Level\n2024,,100\nCopper,-20,80\nPrice,5,85\n2025,,85");
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    draw(COPPER, "Effect on value");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(click).toHaveBeenCalledOnce();
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toBe("effect-on-value.csv");
  });

  it("writes a step that rounds to nothing as 0, without a sign (AC-42)", () => {
    draw({ start: ["a", 100], steps: [["Small", -0.3]], end: ["c", 99.7] });
    expect(tipOf("Small")).toBe("Small\n0\nfrom 100 to 100");
    expect(screen.queryByText("−0")).toBeNull();
  });
});

const effect = (cause: string, value_change: number) => ({ cause, value_change, basis: "evidence", line: "price", source: null });
const folder = (answer: Record<string, unknown>[]) => ({
  steps: [{ step: "calculation", record: { content: { results: answer.map((a, i) => ({ company: `Co ${i + 1}`, answer: { unit: "USD million", warnings: [], value_change_range: null, value_change_pct: null, ...a } })) } } }],
}) as unknown as FolderView;
const value = (enterprise_value: number) => ({ enterprise_value, years: [] });

describe("Waterfall in the calculation step", () => {
  it("goes from the value without to the value with, with Together (AC-22)", () => {
    render(<CalculationStep folder={folder([{ before: value(1000), after: value(962), effects: [effect("Copper", -30), effect("Tariff", -10)], joint_change: 2, value_change: -38 }])} />);
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const rows = within(screen.getByRole("table", { name: "From the value without to the value with the effect" })).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(rows).toEqual([["Without the effect", "", "1,000"], ["Copper", "−30", "970"], ["Tariff", "−10", "960"], ["Together", "+2", "962"], ["With the effect", "", "962"]]);
    expect(screen.getByText(/“Together” is what only all of them explain/)).toBeTruthy();
  });

  it("has no Together step when it is 0 (AC-23)", () => {
    render(<CalculationStep folder={folder([{ before: value(100), after: value(90), effects: [effect("Copper", -10)], joint_change: 0, value_change: -10 }])} />);
    expect(screen.getByRole("img", { name: "Copper, −10, from 100 to 90" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /^Together/ })).toBeNull();
    expect(screen.queryByText(/only all of them explain/)).toBeNull();
    expect(screen.getByRole("table", { name: "Effects on the value of Co 1" })).toBeTruthy();
  });

  it("leaves the chart out without a value with the effect (AC-44)", () => {
    render(<CalculationStep folder={folder([{ before: value(100), after: null, effects: [effect("Copper", -10)], joint_change: null, value_change: null }])} />);
    expect(screen.queryByText("From the value without to the value with the effect")).toBeNull();
    expect(screen.getByText("Cash flows, USD million")).toBeTruthy();
  });

  it("follows the company of the tab (AC-45)", () => {
    render(<CalculationStep folder={folder([
      { before: value(100), after: value(90), effects: [effect("Copper", -10)], joint_change: null, value_change: -10 },
      { before: value(500), after: value(520), effects: [effect("Gas", 20)], joint_change: null, value_change: 20 },
    ])} />);
    fireEvent.click(screen.getByRole("tab", { name: "Co 2" }));
    expect(screen.getByRole("img", { name: "Gas, +20, from 500 to 520" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /^Copper/ })).toBeNull();
  });
});
