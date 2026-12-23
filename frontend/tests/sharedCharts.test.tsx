import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { Chart, type ChartProps } from "../src/components/charts/charts";

afterEach(cleanup);

const TONS: Omit<ChartProps, "type"> = {
  rows: [{ label: "Utilities", values: [100, 40] }, { label: "Materials", values: [50, 60] }],
  name: "Emissions",
  series: ["Fund One", "Fund Two"],
  format: (v, i) => `${v} ${i === 0 ? "t" : "kt"}`,
  colors: ["#111111", "#222222"],
};

describe("shared charts", () => {
  it("draws plain rows in the colours, series names and format of the caller", () => {
    const { container } = render(<Chart type="bar" {...TONS} />);
    const bars = [...container.querySelectorAll("rect")];
    expect(bars.map((b) => b.getAttribute("fill"))).toEqual(["#111111", "#222222", "#111111", "#222222"]);
    expect(bars[1].textContent).toBe("Utilities · Fund Two: 40 kt");
    expect(container.querySelector(".pb-ch-legend")!.textContent).toBe("Fund OneFund Two");
  });

  it("names both values in the tooltip of a treemap box unless the caller words it", () => {
    const box = (tip?: ChartProps["tip"]) => render(<Chart type="treemap" {...TONS} tip={tip} />).container.querySelector("rect")!.textContent;
    expect(box()).toBe("Utilities: Fund One 100 t, Fund Two 40 kt");
    expect(box((row) => `just ${row.label}`)).toBe("just Utilities");
  });

  it("gives each line the colour its legend entry shows", () => {
    const { container } = render(<Chart type="line" {...TONS} colors={["#111111", "#222222", "#333333"]} />);
    const lines = [...container.querySelectorAll("polyline")].map((l) => l.getAttribute("stroke"));
    const legend = [...container.querySelectorAll<HTMLElement>(".pb-ch-legend i")].map((i) => i.style.background);
    expect(lines).toEqual(["#222222", "#333333"]);
    expect(legend).toEqual(["rgb(34, 34, 34)", "rgb(51, 51, 51)"]);
  });

  it.each(["bar", "line"] as const)("leaves room for long labels on the value axis of a %s chart", (type) => {
    const { container } = render(<Chart type={type} name="Items" format={(v) => v.toLocaleString("en-US")} rows={[{ label: "2024", values: [1_260_167] }, { label: "2025", values: [54_611] }]} />);
    const labels = [...container.querySelectorAll('text[text-anchor="end"]')];
    expect(labels.map((t) => t.textContent)).toContain("630,083.5");
    // a digit is at most 6 units wide at this font size
    for (const t of labels) expect(Number(t.getAttribute("x")) - t.textContent!.length * 6).toBeGreaterThanOrEqual(0);
  });
});
