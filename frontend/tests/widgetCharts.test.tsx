import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PALETTES, contrastWithWhite, paletteStyle, type PaletteName } from "../src/components/charts/palettes";
import { WIDGET_CHARTS, asDrawn, drawable, whyNot, withOther, type Figure, type WidgetChartType } from "../src/components/charts/widget/figure";
import { squares } from "../src/components/charts/widget/parts";
import { ticks } from "../src/components/charts/widget/text";
import { squarify } from "../src/components/charts/widget/treemap";
import { WidgetChart } from "../src/components/charts/widget/WidgetChart";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** Draws the charts at this width; without it they are 600 px wide. */
const placeOf = (width: number) => vi.stubGlobal("ResizeObserver", class {
  constructor(private readonly tell: (entries: { contentRect: { width: number } }[]) => void) {}
  observe() { this.tell([{ contentRect: { width } }]); }
  disconnect() { /* nothing to stop */ }
});

const row = (label: string, ...values: (number | null)[]) => ({ key: label, label, values });
const figure = (over: Partial<Figure> = {}): Figure => ({
  title: "Weight by sector",
  rows: [row("Utilities", 60), row("Materials", 30), row("Cash", 10)],
  series: [{ name: "Fund One", color: 0 }],
  format: (v) => `${v}%`,
  additive: true,
  ...over,
});
const twoFunds = (over: Partial<Figure> = {}) => figure({
  rows: [row("Utilities", 60, 20), row("Materials", 40, 80)], series: [{ name: "Fund One", color: 0 }, { name: "Fund Two", color: 3 }], compared: true, ...over,
});
const tips = (container: HTMLElement) => [...container.querySelectorAll("[data-tip]")].map((e) => e.getAttribute("data-tip"));
const texts = (container: HTMLElement) => [...container.querySelectorAll("svg text")].map((e) => e.textContent);

const dots = [{ x: 4, y: 200, size: 10 }];
const scatter = { across: "ESG score", note: "Size: value.", empty: "No dots.", formatY: String, tip: () => "tip" };
const DRAWABLE: Record<WidgetChartType, Figure> = {
  bar: figure(), ranking: figure(), lollipop: figure(), donut: figure(), waffle: figure(), treemap: figure(),
  line: figure({ overTime: true }), scatter: figure({ scatter, rows: [{ ...row("Utilities", 60), dots }] }),
  stacked: twoFunds(), heatmap: twoFunds(), small: twoFunds(), diverging: twoFunds(),
};

describe("widget charts", () => {
  it.each(WIDGET_CHARTS.map((c) => c.id))("draws a %s chart named by its title, without a broken number", (type) => {
    const { container } = render(<WidgetChart type={type} figure={DRAWABLE[type]} />);
    expect(container.querySelector("svg")!.getAttribute("aria-label")).toBe("Weight by sector");
    expect(container.innerHTML).not.toMatch(/NaN|Infinity|undefined/);
  });

  it("draws shares below 1 at their full length", () => {
    const { container } = render(<WidgetChart type="ranking" figure={figure({ rows: [row("A", 0.4), row("B", 0.2)] })} />);
    const [a, b] = [...container.querySelectorAll("rect")].map((r) => Number(r.getAttribute("width")));
    expect(a).toBeGreaterThan(500);
    expect(b).toBeCloseTo(a / 2);
  });

  it("shows a missing fact as a dash, never as 0", () => {
    const esg = twoFunds({ additive: false, rows: [row("Utilities", 4, null), row("Materials", 6, 2)] });
    for (const type of ["ranking", "heatmap", "diverging"] as const) {
      const { container, unmount } = render(<WidgetChart type={type} figure={esg} />);
      expect(texts(container)).toContain("–");
      expect(texts(container)).not.toContain("0%");
      unmount();
    }
  });

  it("puts several measures beside each other on their own scales, below each other where the place is narrow", () => {
    const measures = figure({
      ownScales: true, rows: [{ ...row("Utilities", 60, 0.5) }, row("Materials", 30, null)],
      series: [{ name: "Items voted", color: 0 }, { name: "Share against", color: 1, format: (v) => `${100 * v} of 100` }],
    });
    const wide = render(<WidgetChart type="ranking" figure={measures} />).container;
    expect(texts(wide)).toEqual(["Items voted", "Share against", "Utilities", "60%", "50 of 100", "Materials", "30%", "–"]);
    cleanup();
    placeOf(300);
    const narrow = render(<WidgetChart type="ranking" figure={measures} />).container;
    expect(texts(narrow).filter((t) => t === "Utilities")).toHaveLength(2); // the labels stand beside each block
  });

  it("turns the names of narrow heat map columns upright instead of cutting them", () => {
    placeOf(500);
    const names = ["Emerging Markets", "North America", "Europe (ex-UK)", "Asia-Pacific (Dev.)", "United Kingdom", "Latin America", "Middle East and Africa", "Other countries of the world", "Extraterritorial"];
    const { container } = render(<WidgetChart type="heatmap" figure={figure({ rows: [row("Utilities", ...names.map((_, i) => i + 1))], series: names.map((name, i) => ({ name, color: i % 5 })) })} />);
    const heads = [...container.querySelectorAll("svg text[transform]")];
    expect(heads.map((t) => t.textContent)).toEqual(names);
  });

  it("keeps the "<" of a tiny value in a narrow heat map cell (ten-small-ux-findings AC-69)", () => {
    placeOf(200);
    const share = (v: number) => (v < 0.000001 ? "<EUR 0.0001m" : `EUR ${v}m`);
    const { container } = render(<WidgetChart type="heatmap" figure={twoFunds({ rows: [row("Utilities", 0.00000004, 0.31)], format: share })} />);
    expect(texts(container)).toContain("<0.0001");
  });

  it("gives long row labels more room before it cuts them", () => {
    const start = (label: string) => {
      const { container, unmount } = render(<WidgetChart type="ranking" figure={figure({ rows: [row(label, 60)] })} />);
      const x = Number(container.querySelector("rect[data-tip]")!.getAttribute("x"));
      unmount();
      return x;
    };
    placeOf(400);
    expect(start("Internationalisation of the board")).toBeGreaterThan(start("Utilities"));
  });

  it("labels the last point of a long line and its peak", () => {
    const rows = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep"].map((m, i) => row(m, i === 2 ? 50 : i + 1));
    const { container } = render(<WidgetChart type="line" figure={figure({ overTime: true, rows })} />);
    expect([...container.querySelectorAll(".wg-value")].map((t) => t.textContent).sort()).toEqual(["50%", "9%"]);
  });

  it("says so when there is nothing to show", () => {
    render(<WidgetChart type="donut" figure={figure({ rows: [row("Utilities", 0)] })} />);
    expect(screen.getByText("Nothing to show.")).toBeTruthy();
  });

  it("shows a donut of one part as its number and name, and keeps its tip", () => {
    const { container } = render(<WidgetChart type="donut" figure={figure({ rows: [row("Europe", 80), row("Asia", 0)] })} />);
    expect(texts(container)).toEqual(["100.0%", "Europe\u200380%"]);
    expect(tips(container)[0]).toContain("Europe");
  });

  it("draws no ring for a second part that reads as 0.0%", () => {
    const { container } = render(<WidgetChart type="donut" figure={figure({ rows: [row("Europe", 9999), row("Not linked", 1)] })} />);
    expect(texts(container)[1]).toContain("Europe");
    expect(container.querySelector("path")).toBeNull();
  });

  it("stacks one bar per compared portfolio, cut by the rows", () => {
    const { container } = render(<WidgetChart type="stacked" figure={twoFunds()} />);
    expect(tips(container)).toEqual(["Fund One, Utilities\n60%, 60.0%", "Fund One, Materials\n40%, 40.0%", "Fund Two, Utilities\n20%, 20.0%", "Fund Two, Materials\n80%, 80.0%"]);
  });

  it("gives each line the colour of its legend entry", () => {
    const { container } = render(<WidgetChart type="line" figure={twoFunds({ overTime: true })} />);
    expect([...container.querySelectorAll("polyline")].map((l) => l.getAttribute("stroke"))).toEqual(["var(--c0)", "var(--c3)"]);
    expect([...container.querySelectorAll<HTMLElement>(".wg-legend i")].map((i) => i.style.background)).toEqual(["var(--c0)", "var(--c3)"]);
  });

  it.each([["one month", [row("2026-09", 2000)]], ["a flat line", [row("2026-08", 2000), row("2026-09", 2000)]]])("draws %s on an axis from zero", (_, rows) => {
    const { container } = render(<WidgetChart type="line" figure={figure({ overTime: true, rows })} />);
    expect(container.innerHTML).not.toContain("NaN");
    expect(texts(container)).toContain("0%");
    expect([...container.querySelectorAll("circle")].map((c) => c.getAttribute("cy"))).toEqual(rows.map(() => "28"));
  });

  it("orders the parts of two portfolios by their sum", () => {
    const { container } = render(<WidgetChart type="donut" figure={twoFunds()} />);
    expect(tips(container)[1]).toBe("Materials, Fund One\n40%\u200340.0%");
  });

  it("leaves the values out when they are turned off", () => {
    const { container } = render(<WidgetChart type="ranking" figure={figure()} values={false} />);
    expect(texts(container)).toEqual(["Utilities", "Materials", "Cash"]);
  });

  it("writes the values of grouped bars all or not at all", () => {
    const wide = twoFunds({ format: (v) => `EUR ${v} million and more` });
    expect(render(<WidgetChart type="bar" figure={wide} />).container.querySelector(".wg-value")).toBeNull();
    expect(render(<WidgetChart type="bar" figure={twoFunds()} />).container.querySelectorAll(".wg-value").length).toBe(4);
  });

  it("opens a row with the mouse and the keyboard, and only a row that opens something is a button", () => {
    const onOpen = vi.fn();
    render(<WidgetChart type="ranking" figure={figure({ rows: [{ ...row("Utilities", 60), onOpen }, row("Cash", 10)] })} />);
    const button = screen.getByRole("button", { name: "Utilities, 60%" });
    fireEvent.click(button);
    fireEvent.keyDown(button, { key: "Enter" });
    fireEvent.keyDown(button, { key: " " });
    expect(onOpen).toHaveBeenCalledTimes(3);
  });

  it("shows the text of a mark beside the pointer", () => {
    const { container } = render(<WidgetChart type="ranking" figure={figure()} />);
    fireEvent.pointerMove(container.querySelector("[data-tip]")!);
    expect(document.querySelector(".wg-tip")!.textContent).toBe("Utilities\n60%");
    fireEvent.pointerLeave(container.querySelector(".wg-chart")!);
    expect(document.querySelector(".wg-tip")).toBeNull();
  });
});

describe("figures of a widget", () => {
  const one = { compared: 1, additive: true, splits: true, dots: true };
  const allowed = (offer: Parameters<typeof whyNot>[1]) => WIDGET_CHARTS.map((c) => c.id).filter((id) => whyNot(id, offer) === null);

  it("offers the chart types that can show the figure and says why the others cannot", () => {
    expect(allowed(one)).toEqual(["bar", "ranking", "lollipop", "donut", "waffle", "treemap", "scatter", "stacked", "heatmap", "small"]);
    expect(whyNot("line", one)).toBe("For figures over time");
    expect(whyNot("diverging", one)).toBe("Needs a comparison");
    expect(whyNot("heatmap", { ...one, splits: false })).toBe("Needs a figure that can be split");
    expect(whyNot("donut", { ...one, additive: false })).toBe("Not for this figure");
  });

  it("allows a diverging chart for two portfolios only, and time charts for months only", () => {
    expect(whyNot("diverging", { ...one, compared: 2 })).toBeNull();
    expect(whyNot("treemap", { ...one, compared: 3 })).toBe("Not for this figure");
    expect(allowed({ compared: 1, overTime: true })).toEqual(["bar", "line", "heatmap", "small"]);
  });

  it("draws the plain type when a comparison was taken away or the figure cannot be shown", () => {
    expect(drawable("diverging", figure({ compared: true }))).toBe("ranking");
    expect(drawable("diverging", twoFunds())).toBe("diverging");
    expect(drawable("donut", figure({ additive: false }))).toBe("ranking");
    expect(drawable("ranking", figure({ overTime: true }))).toBe("line");
    expect(drawable("stacked", twoFunds({ compared: false }))).toBe("stacked");
  });

  it("adds up the rows after the fifth, so the parts still make the whole", () => {
    const parts = withOther([9, 8, 7, 6, 5, 4, 3].map((v, i) => row(`S${i}`, v)));
    expect(parts.map((p) => p.values[0])).toEqual([9, 8, 7, 6, 5, 7]);
    expect(parts[5].label).toBe("Other (2)");
  });

  it("keeps a zero that is a fact and drops a zero that is an empty part", () => {
    const rows = [row("A", 3), row("B", 0), row("C", null)];
    expect(asDrawn("ranking", figure({ rows })).rows.map((r) => r.label)).toEqual(["A"]);
    expect(asDrawn("ranking", figure({ rows, additive: false })).rows.map((r) => r.label)).toEqual(["A", "B"]);
  });

  it("draws at most six lines over time, the last one for all others", () => {
    const series = Array.from({ length: 8 }, (_, i) => ({ name: `P${i}`, color: i }));
    const drawn = asDrawn("line", figure({ overTime: true, series, rows: [row("2026-08", 1, 2, 3, 4, 5, 6, 7, 8), row("2026-09", 1, 1, 1, 1, 1, 1, 1, 1)] }));
    expect(drawn.series.map((s) => s.name)).toEqual(["P7", "P6", "P5", "P4", "P3", "Other (3)"]);
    expect(drawn.rows.map((r) => r.values[5])).toEqual([6, 3]);
  });

  it("fills exactly 100 squares", () => {
    expect(squares([1, 1, 1])).toEqual([34, 33, 33]);
    expect(squares([2, 1]).reduce((a, b) => a + b)).toBe(100);
  });

  it("fills the whole area of a treemap in proportion to the values", () => {
    const boxes = squarify([6, 3, 1], 100, 50);
    expect(boxes.map((b) => Math.round(b.width * b.height))).toEqual([3000, 1500, 500]);
  });

  it("puts round numbers on an axis that covers all values", () => {
    expect(ticks(12_500)).toEqual([0, 5000, 10_000, 15_000]);
    expect(ticks(10, 6.4)).toEqual([6, 7, 8, 9, 10]);
    expect(ticks(2000, 2000).length).toBe(2);
  });
});

describe("palettes", () => {
  it("has eight palettes of six colours and lightens a palette on the dark theme unless it is readable on both", () => {
    expect(Object.values(PALETTES).map((p) => p.length)).toEqual(Array(8).fill(6));
    expect(paletteStyle("App")).toMatchObject({ "--c0": "#2A6FBB", "--d0": "#2A6FBB" });
    expect(paletteStyle("Newsprint")).toMatchObject({ "--c0": "light-dark(#2C4F8C, color-mix(in oklab, #2C4F8C 68%, white))", "--d0": "#2C4F8C" });
  });

  it("keeps white text readable on every area colour", () => {
    for (const name of Object.keys(PALETTES) as PaletteName[])
      for (const [variable, color] of Object.entries(paletteStyle(name)))
        if (variable.startsWith("--d")) expect(contrastWithWhite(color), `${name} ${variable}`).toBeGreaterThanOrEqual(4.5);
  });
});
