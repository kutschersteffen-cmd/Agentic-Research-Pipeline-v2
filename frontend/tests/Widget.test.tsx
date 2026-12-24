import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { EditWidgetPanel, type EditWidgetPanelProps } from "../src/components/charts/widget/EditWidgetPanel";
import { Widget, type WidgetProps } from "../src/components/charts/widget/Widget";

afterEach(cleanup);

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("Widget", () => {
  const props: WidgetProps = {
    title: "Sector allocation", subtitle: "Weight by sector", show: "chart", chart: "ranking",
    figure: { title: "Sector allocation", rows: [{ key: "u", label: "Utilities", values: [1] }], series: [{ name: "Fund One", color: 0 }], format: String },
    table: <p>the table</p>, onShow: vi.fn(), onEdit: vi.fn(), onExport: vi.fn(),
  };

  it("is a region named by its title that shows the chart or the table", () => {
    const { rerender } = render(<Widget {...props} />);
    const region = screen.getByRole("region", { name: "Sector allocation" });
    expect(region.querySelector(".wg-chart svg")).toBeTruthy();
    rerender(<Widget {...props} show="table" />);
    expect(within(region).getByText("the table")).toBeTruthy();
    expect(region.querySelector(".wg-chart svg")).toBeNull();
    expect(screen.getByRole("button", { name: "Table" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("passes its buttons on", () => {
    render(<Widget {...props} />);
    press("Table"); press("Export"); press("Edit");
    expect(props.onShow).toHaveBeenCalledWith("table");
    expect(props.onExport).toHaveBeenCalledOnce();
    expect(props.onEdit).toHaveBeenCalledOnce();
  });
});

describe("EditWidgetPanel", () => {
  const onChange = vi.fn();
  const props: EditWidgetPanelProps = {
    settings: { title: "Sector allocation", show: "table", chart: "ranking", measure: "weight", splitBy: null, group: "sector", width: 3 },
    onChange, onDone: vi.fn(), offer: { compared: 1, additive: true, splits: true },
    groups: [{ id: "sector", label: "Sector" }, { id: "region", label: "Region" }],
    measures: [{ id: "weight", label: "Weight" }, { id: "esg", label: "ESG score" }],
    splits: [{ id: "region", label: "Region" }, { id: "country", label: "Country" }],
  };
  const choose = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  it("shows the chart when a type is chosen, and names the reason on a type that cannot be", () => {
    render(<EditWidgetPanel {...props} />);
    press("Treemap");
    expect(onChange).toHaveBeenLastCalledWith({ chart: "treemap", show: "chart" });
    const line = screen.getByRole("button", { name: "Line" }) as HTMLButtonElement;
    expect([line.disabled, line.title]).toEqual([true, "For figures over time"]);
  });

  it("reports each change on its own", () => {
    render(<EditWidgetPanel {...props} />);
    choose("What to show", "region");
    expect(onChange).toHaveBeenLastCalledWith({ group: "region" });
    choose("Measure", "esg");
    expect(onChange).toHaveBeenLastCalledWith({ measure: "esg" });
    choose("Title", "Mine");
    expect(onChange).toHaveBeenLastCalledWith({ title: "Mine" });
    press("Full");
    expect(onChange).toHaveBeenLastCalledWith({ width: 6 });
  });

  it("offers a split only to a chart that shows one, and none during a comparison", () => {
    const split = () => screen.getByLabelText("Split by") as HTMLSelectElement;
    const { rerender } = render(<EditWidgetPanel {...props} />);
    expect([split().disabled, split().selectedOptions[0].text]).toEqual([true, "No split"]);
    rerender(<EditWidgetPanel {...props} settings={{ ...props.settings, chart: "heatmap" }} />);
    choose("Split by", "country");
    expect(onChange).toHaveBeenLastCalledWith({ splitBy: "country" });
    rerender(<EditWidgetPanel {...props} settings={{ ...props.settings, chart: "heatmap" }} comparedBy="The two portfolios" />);
    expect([split().disabled, split().selectedOptions[0].text]).toEqual([true, "The two portfolios"]);
  });
});
