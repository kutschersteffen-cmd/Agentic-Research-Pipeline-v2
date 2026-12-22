import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { CHARTS, Chart, type ChartType } from "../src/features/stewardiq/proxybeacon/charts";
import type { StatsRow } from "../src/features/stewardiq/proxybeacon/votingStats";

afterEach(cleanup);

const fig = (items: number, against: number) => ({ meetings: 2, items, voted: items - 1, against_management: against, against_pct: Math.round((against / items) * 10000) / 100 });
const ONE: StatsRow[] = [{ key: "2024", ...fig(10, 2) }, { key: "2025", ...fig(30, 9) }, { key: "2026", ...fig(20, 1) }];
const TWO: StatsRow[] = ["2024", "2025", "2026"].flatMap((y, i) => ["Europe", "North America"].map((r, j) => ({ key: y, key2: r, ...fig(10 + i * 5 + j, 1 + i + j) })));

describe("Chart", () => {
  it.each(CHARTS.filter((c) => !("needsSplit" in c)).map((c) => c.id))("draws %s from one grouping", (type: ChartType) => {
    render(<Chart type={type} rows={ONE} measure="items" />);
    expect(screen.getAllByRole("img").length).toBeGreaterThan(0);
  });

  it.each(CHARTS.filter((c) => "split" in c).map((c) => c.id))("draws %s from two groupings", (type: ChartType) => {
    render(<Chart type={type} rows={TWO} measure="against_pct" />);
    expect(screen.getAllByRole("img").length).toBeGreaterThan(0);
  });

  it("draws one heat map cell per year and region, labelled with the value", () => {
    const { container } = render(<Chart type="heatmap" rows={TWO} measure="items" />);
    expect(container.querySelectorAll("rect").length).toBe(6);
    expect(container.textContent).toContain("Europe");
    expect(container.textContent).toContain("North America");
  });

  it("draws a waffle of exactly 100 cells that adds up to 100%", () => {
    const { container } = render(<Chart type="waffle" rows={ONE} measure="items" />);
    expect(container.querySelectorAll("svg rect").length).toBe(100);
  });

  it("draws one panel per second group for small multiples", () => {
    render(<Chart type="small" rows={TWO} measure="items" />);
    expect(screen.getAllByRole("figure").length).toBe(2);
  });

  it("splits the treemap by items and keeps one box per group", () => {
    const { container } = render(<Chart type="treemap" rows={ONE} measure="items" />);
    expect(container.querySelectorAll("svg rect").length).toBe(3);
  });

  it("says so when there is nothing to draw", () => {
    render(<Chart type="bar" rows={[]} measure="items" />);
    expect(screen.getByText("Nothing to show.")).toBeTruthy();
  });

  it("adds an Other slice so a donut adds up to the whole", () => {
    const many: StatsRow[] = Array.from({ length: 10 }, (_, i) => ({ key: `G${i}`, ...fig(10, 1) }));
    const { container } = render(<Chart type="donut" rows={many} measure="items" />);
    expect(container.textContent).toContain("Other");
    expect(container.textContent).toContain("100"); // the centre is the sum of all ten groups
    expect(screen.getAllByRole("img")[0].textContent).toContain("100");
  });

  it("never sums percentages: a donut, stacked share or waffle of Against % shows items instead", () => {
    for (const type of ["donut", "stacked", "waffle"] as const) {
      const { container, unmount } = render(<Chart type={type} rows={ONE} measure="against_pct" />);
      expect(container.textContent).not.toContain("Against %"); // drawn as the items it was asked about, never as a sum of percentages
      expect(container.querySelector("svg")!.getAttribute("aria-label")).toContain("Items");
      unmount();
    }
  });

  it("numbers the bars of small multiples with many values and lists what the numbers mean", () => {
    const keys = Array.from({ length: 8 }, (_, i) => `Category ${i}`);
    const rows: StatsRow[] = keys.flatMap((k, i) => ["2024", "2025"].map((y) => ({ key: k, key2: y, ...fig(10 + i, 1) })));
    const { container } = render(<Chart type="small" rows={rows} measure="items" />);
    expect(screen.getAllByRole("figure").length).toBe(2);
    expect(container.querySelectorAll("ol li").length).toBe(8);
    expect(container.textContent).toContain("Category 7");
  });

  it("keeps slanted bar labels inside the drawing by making it taller", () => {
    const many: StatsRow[] = Array.from({ length: 12 }, (_, i) => ({ key: `DIRECTOR ELECTIONS ${i}`, ...fig(10, 1) }));
    const { container } = render(<Chart type="bar" rows={many} measure="items" />);
    expect(container.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 560 274");
  });
});
