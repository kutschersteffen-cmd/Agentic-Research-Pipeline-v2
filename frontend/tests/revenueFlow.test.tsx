import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Flow, type FlowBusiness } from "../src/components/charts/widget/Flow";
import { RevenueFlow } from "../src/pages/theme-builder/RevenueFlow";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const placeOf = (width: number) => vi.stubGlobal("ResizeObserver", class {
  constructor(private readonly tell: (entries: { contentRect: { width: number } }[]) => void) {}
  observe() { this.tell([{ contentRect: { width } }]); }
  disconnect() { /* nothing to stop */ }
});

const business = (name: string, amount: number, outcome: FlowBusiness["outcome"]): FlowBusiness => ({ name, revenue: `$${amount} million`, amount, outcome });
const THREE = [business("Grid", 60, "fully"), business("Metering", 25, "partly"), business("Other", 15, "no")];
const buttons = (c: HTMLElement) => [...c.querySelectorAll<SVGGElement>(".sk-node")];

describe("revenue flow", () => {
  it("shows the businesses and what counts, with whole-percent shares", () => {
    const { container } = render(<Flow company="Itron" businesses={THREE} />);
    expect(buttons(container).map((b) => b.getAttribute("aria-label"))).toEqual([
      "Itron", "Grid, $60 million, Counts", "Metering, $25 million, Counts partly", "Other, $15 million, Does not count",
      "Counts, 60 %", "Counts partly, 25 %", "Does not count, 15 %",
    ]);
  });

  it("leaves out an outcome without a business and writes a share below 1 as <1 %", () => {
    const { container } = render(<Flow company="Itron" businesses={[business("Grid", 999, "fully"), business("Tiny", 1, "no")]} />);
    const labels = buttons(container).map((b) => b.getAttribute("aria-label"));
    expect(labels).toContain("Does not count, <1 %");
    expect(labels.some((l) => l?.startsWith("Counts partly"))).toBe(false);
  });

  it("orders the businesses by outcome, then by the largest amount", () => {
    const { container } = render(<Flow company="C" businesses={[business("Small in", 5, "fully"), business("Out", 50, "no"), business("Big in", 30, "fully")]} />);
    expect(buttons(container).slice(1, 4).map((b) => b.getAttribute("aria-label")?.split(",")[0])).toEqual(["Big in", "Small in", "Out"]);
  });

  it("keeps a bar on a click and ends it on a second click", () => {
    const { container } = render(<Flow company="Itron" businesses={THREE} />);
    const counts = buttons(container).find((b) => b.getAttribute("aria-label") === "Counts, 60 %")!;
    fireEvent.click(counts);
    expect(counts.getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelectorAll(".sk-node[data-dim]").length).toBe(4);
    fireEvent.click(counts);
    expect(counts.getAttribute("aria-pressed")).toBe("false");
    expect(container.querySelectorAll("[data-dim]").length).toBe(0);
  });

  it("ends the kept bar with Escape and moves between bars with the arrow keys", () => {
    const { container } = render(<Flow company="Itron" businesses={THREE} />);
    const [first, second] = buttons(container);
    expect(buttons(container).filter((b) => b.tabIndex === 0)).toEqual([first]);
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(document.activeElement).toBe(second);
    fireEvent.keyDown(second, { key: "Enter" });
    expect(second.getAttribute("aria-pressed")).toBe("true");
    fireEvent.keyDown(second, { key: "Escape" });
    expect(second.getAttribute("aria-pressed")).toBe("false");
  });

  it("makes a company a heading with two columns below 480 px and never cuts a name", () => {
    placeOf(390);
    const long = "A division with a very long name that needs several lines to be read in full";
    const { container } = render(<Flow company="Itron" businesses={[business(long, 60, "fully"), business("Other", 40, "no")]} />);
    expect(buttons(container).map((b) => b.getAttribute("aria-label")?.split(",")[0])).not.toContain("Itron");
    const text = [...container.querySelectorAll("text")].map((t) => t.textContent).join(" ");
    expect(text).toContain("Itron");
    expect(text.replace(/\s+/g, " ")).toContain(long);
    expect(text).not.toContain("…");
  });

  it("gives a business of 0 a bar of 2 px", () => {
    const { container } = render(<Flow company="C" businesses={[business("Grid", 10, "fully"), business("None", 0, "no")]} />);
    const bars = [...container.querySelectorAll(".sk-bar")].map((r) => Number(r.getAttribute("height")));
    expect(Math.min(...bars)).toBe(2);
  });
});

describe("the flow in the panel", () => {
  const reading = (amounts: (number | null)[]) => THREE.map((b, i) => ({ name: b.name, revenue: b.revenue, matches: b.outcome, amount: amounts[i], source: null }));
  const list = <ul><li>the list of today</li></ul>;

  it("shows only the list when a business has no amount", () => {
    render(<RevenueFlow company="Itron" businesses={reading([60, null, 15])} table={list} />);
    expect(screen.getByText("the list of today")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Chart" })).toBeNull();
  });

  it("opens as a chart, switches to the list of today and back", () => {
    const { container } = render(<RevenueFlow company="Itron" businesses={reading([60, 25, 15])} table={list} />);
    expect(container.querySelector("svg")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByText("the list of today")).toBeTruthy();
    expect(container.querySelector("svg")).toBeNull();
  });

  it("exports the businesses as a file named after the company", async () => {
    let blob: Blob | undefined, name = "";
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => { blob = b; return "blob:x"; }, revokeObjectURL: () => undefined });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
    render(<RevenueFlow company="Itron Inc." businesses={reading([60, 25, 15])} table={list} />);
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(name).toBe("itron-inc-revenue.csv");
    expect(await blob!.text()).toBe("Business,Revenue,Amount,Counts\nGrid,$60 million,60,Counts\nMetering,$25 million,25,Counts partly\nOther,$15 million,15,Does not count");
    click.mockRestore();
  });
});
