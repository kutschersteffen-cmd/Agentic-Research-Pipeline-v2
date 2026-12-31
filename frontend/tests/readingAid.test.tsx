import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { Figure } from "../src/components/charts/widget/figure";
import { changeText, readingRows } from "../src/components/charts/widget/reading";
import { Picture, WidgetChart } from "../src/components/charts/widget/WidgetChart";

afterEach(() => { cleanup(); });

/** Draws the charts 600 px wide. */
vi.stubGlobal("ResizeObserver", class {
  constructor(private readonly tell: (entries: { contentRect: { width: number } }[]) => void) {}
  observe() { this.tell([{ contentRect: { width: 600 } }]); }
  disconnect() { /* nothing to stop */ }
});

const pct = (v: number) => `${v.toFixed(1)}%`;
const years = (over: Partial<Figure> = {}): Figure => ({
  title: "Weight over time",
  rows: [{ key: "2024", label: "2024", values: [10, 20] }, { key: "2025", label: "2025", values: [12.5, 19] }],
  series: [{ name: "A", color: 0 }, { name: "B", color: 1 }],
  format: pct, overTime: true, ...over,
});
const place = () => document.querySelector<HTMLElement>(".rl")!;
const box = () => document.querySelector(".rl-box");
const boxRows = () => [...box()!.querySelectorAll(":scope > div")].map((r) => r.textContent);
const boxLabel = () => box()!.querySelector("strong")!.textContent;
/** Slot of 2024 is the left half of the plot, 2025 the right one. */
const [IN_2024, IN_2025] = [100, 500];

describe("reading aid of a line chart", () => {
  it("shows both values and the change against the point before (AC-1)", () => {
    render(<WidgetChart type="line" figure={years()} />);
    fireEvent.pointerMove(place(), { clientX: IN_2025, clientY: 50 });
    expect(boxLabel()).toBe("2025");
    expect(boxRows()).toEqual(["B19.0%−1.0 pts", "A12.5%+2.5 pts"]);
    expect(box()!.querySelector("p")!.textContent).toBe("Right: change from 2024");
  });

  it("has no changes and no last line at the first point (AC-2)", () => {
    render(<WidgetChart type="line" figure={years()} />);
    fireEvent.pointerMove(place(), { clientX: IN_2024, clientY: 50 });
    expect(boxRows()).toEqual(["B20.0%", "A10.0%"]);
    expect(box()!.querySelector("p")).toBeNull();
  });

  it("puts a series without a value last, with a dash and no change (AC-3)", () => {
    const figure = years({ rows: [{ key: "2024", label: "2024", values: [10, 20] }, { key: "2025", label: "2025", values: [12.5, null] }] });
    render(<WidgetChart type="line" figure={figure} />);
    fireEvent.pointerMove(place(), { clientX: IN_2025, clientY: 50 });
    expect(boxRows()).toEqual(["A12.5%+2.5 pts", "B–"]);
  });

  it("writes the change in the format of the figure (AC-4)", () => {
    const dollars = (v: number) => "$" + (v / 1e6).toFixed(1) + "m";
    expect(changeText(1.2e6, 1.0e6, dollars)).toBe("+$0.2m");
    expect(changeText(1.0e6, 1.2e6, dollars)).toBe("−$0.2m");
    expect(changeText(1.04e6, 1.0e6, dollars)).toBe("0");
    expect(changeText(10.01, 10, pct)).toBe("0 pts");
    expect(changeText(null, 10, pct)).toBe("");
    expect(changeText(10, null, pct)).toBe("");
  });

  it("keeps the order of the series where values are equal, and gives a dashed target a row (AC-5)", () => {
    const figure = years({
      rows: [{ key: "a", label: "2024", values: [5, 5, 8] }],
      series: [{ name: "A", color: 0 }, { name: "B", color: 1 }, { name: "Target", color: 2, dashed: true }],
    });
    expect(readingRows(figure, 0).map((r) => r.name)).toEqual(["Target", "A", "B"]);
  });

  it("opens at the last point with the keyboard, moves, and closes with Escape (AC-6)", () => {
    render(<WidgetChart type="line" figure={years()} />);
    const slider = screen.getByRole("slider");
    act(() => slider.focus());
    expect(boxLabel()).toBe("2025");
    expect(place().hasAttribute("data-on")).toBe(true);
    fireEvent.keyDown(slider, { key: "ArrowLeft" });
    expect(boxLabel()).toBe("2024");
    expect(slider.getAttribute("aria-valuetext")).toBe("2024: B 20.0%, A 10.0%");
    fireEvent.keyDown(slider, { key: "Escape" });
    expect(place().hasAttribute("data-on")).toBe(false);
    fireEvent.keyDown(slider, { key: "Home" });
    expect(boxLabel()).toBe("2024");
    fireEvent.keyDown(slider, { key: "End" });
    expect(boxLabel()).toBe("2025");
  });

  it("shows the box on a dot and no tip of the dot (AC-39)", () => {
    const { container } = render(<WidgetChart type="line" figure={years()} />);
    fireEvent.pointerMove(container.querySelector("circle")!, { clientX: IN_2024, clientY: 50 });
    expect(box()).not.toBeNull();
    expect(place().hasAttribute("data-on")).toBe(true);
    expect(container.querySelectorAll("[data-tip]")).toHaveLength(0);
  });

  it("has no slider where points open something, keeps them as buttons, and opens the same as before (AC-7, AC-8, AC-40)", () => {
    const open = vi.fn();
    const rows = years().rows.map((r, i) => (i === 1 ? { ...r, onOpen: open } : r));
    render(<WidgetChart type="line" figure={years({ rows })} />);
    expect(screen.queryByRole("slider")).toBeNull();
    const buttons = screen.getAllByRole("button");
    expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual(["2025, A 12.5%, B 19.0%", "2025, A 12.5%, B 19.0%"]);
    act(() => buttons[0].focus());
    expect(boxLabel()).toBe("2025");
    expect(place().hasAttribute("data-on")).toBe(true);
    fireEvent.click(buttons[0]);
    expect(open).toHaveBeenCalledTimes(1);
  });

  it("is left out of a picture for files and slides (AC-9)", () => {
    const { container } = render(<Picture type="line" figure={years()} width={600} values />);
    expect(container.querySelector(".rl, .rl-line, .rl-box")).toBeNull();
    expect(container.querySelectorAll("[data-tip]").length).toBeGreaterThan(0);
  });

  it("marks the label on the axis of the picked point even where the axis leaves it out", () => {
    const rows = Array.from({ length: 24 }, (_, i) => ({ key: String(i), label: "2024-" + String(i + 1).padStart(2, "0") + "-15", values: [i, 2 * i] as (number | null)[] }));
    const { container } = render(<WidgetChart type="line" figure={years({ rows })} />);
    fireEvent.pointerMove(place(), { clientX: 300, clientY: 50 });
    expect(container.querySelector(".rl-now")!.textContent).toMatch(/^2024-\d\d-15$/);
  });

  it("draws the line and the axis mark only while a point is picked, so a board file has none (AC-41)", () => {
    const { container } = render(<WidgetChart type="line" figure={years()} />);
    expect(container.querySelector(".rl-line, .rl-now, .rl-box")).toBeNull();
    fireEvent.pointerMove(place(), { clientX: IN_2025, clientY: 50 });
    expect(container.querySelector(".rl-line .rl-now")).not.toBeNull();
    fireEvent.pointerLeave(place(), { pointerType: "mouse" });
    expect(container.querySelector(".rl-line, .rl-box")).toBeNull();
  });

  it("opens at the last point on Tab after the pointer has been over the chart", () => {
    render(<WidgetChart type="line" figure={years()} />);
    fireEvent.pointerMove(place(), { clientX: IN_2024, clientY: 50 });
    fireEvent.pointerLeave(place(), { pointerType: "mouse" });
    act(() => screen.getByRole("slider").focus());
    expect(boxLabel()).toBe("2025");
  });
});
