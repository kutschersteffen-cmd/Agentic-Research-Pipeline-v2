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
});
