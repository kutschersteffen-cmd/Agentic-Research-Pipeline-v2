import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { WidgetGrid, type GridItem } from "../src/components/charts/widget/WidgetGrid";

/** Three widgets: One and Two side by side (300 px each), Three below them. The grid is 600 px wide. */
const BOXES: Record<string, [left: number, top: number, width: number]> = { a: [0, 100, 300], b: [300, 100, 300], c: [0, 300, 600] };
const items: GridItem[] = [
  { id: "a", title: "One", width: 3, widths: [2, 3, 4, 6] }, { id: "b", title: "Two", width: 3, widths: [2, 3, 4, 6] }, { id: "c", title: "Three", width: 6, widths: [6] },
];

beforeEach(() => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const [left, top, width] = BOXES[this.getAttribute("data-cell") ?? ""] ?? [0, 0, 600];
    return { left, top, width, height: 180, right: left + width, bottom: top + 180, x: left, y: top, toJSON: () => ({}) };
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(600);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

function open(list = items) {
  const onChange = vi.fn();
  render(<WidgetGrid items={list} onChange={onChange}>{(id, grip) => <h2>{grip}{id}</h2>}</WidgetGrid>);
  return onChange;
}
const grip = (title: string) => screen.getByRole("button", { name: `Move ${title}` });
const order = (onChange: ReturnType<typeof vi.fn>) => onChange.mock.lastCall?.[0].map((p: { id: string }) => p.id).join("");
const drag = (from: Element, ...points: [x: number, y: number][]) => {
  fireEvent.pointerDown(from, { button: 0, clientX: 10, clientY: 110 });
  for (const [clientX, clientY] of points) fireEvent.pointerMove(window, { clientX, clientY });
};

describe("WidgetGrid", () => {
  it("moves a widget with the arrow keys, says where it is and keeps the focus on the grip", () => {
    const onChange = open();
    fireEvent.keyDown(grip("Two"), { key: "ArrowLeft" });
    expect(order(onChange)).toBe("bac");
    expect(screen.getByText("Two is now widget 1 of 3.")).toBeTruthy();
    expect(document.activeElement).toBe(grip("Two"));
    fireEvent.keyDown(grip("Two"), { key: "ArrowDown" });
    expect(order(onChange)).toBe("acb");
  });

  it("does nothing at the ends and for other keys", () => {
    const onChange = open();
    fireEvent.keyDown(grip("One"), { key: "ArrowLeft" });
    fireEvent.keyDown(grip("Three"), { key: "ArrowRight" });
    fireEvent.keyDown(grip("Two"), { key: "a" });
    expect(onChange).not.toHaveBeenCalled();
  });

  it("drops a widget where the line shows", () => {
    const onChange = open();
    drag(grip("One"), [500, 150]);
    expect(document.querySelector("[data-cell=b]")!.hasAttribute("data-drop")).toBe(false); // after Two is before Three
    expect(document.querySelector("[data-cell=c]")!.getAttribute("data-drop")).toBe("before");
    fireEvent.pointerUp(window);
    expect(order(onChange)).toBe("bac");
    drag(grip("One"), [300, 460]);
    expect(document.querySelector("[data-cell=c]")!.getAttribute("data-drop")).toBe("after");
    fireEvent.pointerUp(window);
    expect(order(onChange)).toBe("bca");
  });

  it("drops the move on Escape, and a click on the grip is no move", () => {
    const onChange = open();
    drag(grip("One"), [500, 150]);
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.pointerUp(window);
    drag(grip("One"), [12, 111]);
    fireEvent.pointerUp(window);
    fireEvent.pointerDown(grip("One"), { button: 2 });
    fireEvent.pointerMove(window, { clientX: 500, clientY: 150 });
    expect(document.querySelector("[data-state]")).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("scrolls the page while a widget is held at the edge of the screen", () => {
    vi.useFakeTimers();
    open();
    drag(grip("One"), [300, window.innerHeight - 5]);
    vi.advanceTimersByTime(40);
    expect(document.documentElement.scrollTop).toBeGreaterThan(0);
    fireEvent.pointerMove(window, { clientX: 300, clientY: 5 });
    vi.advanceTimersByTime(60);
    expect(document.documentElement.scrollTop).toBeLessThanOrEqual(0);
    fireEvent.pointerCancel(window);
  });

  it("changes the width in steps at the corner", () => {
    const onChange = open();
    const corner = document.querySelector("[data-cell=a] .wg-corner")!;
    drag(corner, [410, 200]);
    expect(screen.getByText("Two thirds")).toBeTruthy();
    fireEvent.pointerUp(window);
    expect(onChange).toHaveBeenLastCalledWith([{ id: "a", width: 4 }, { id: "b", width: 3 }, { id: "c", width: 6 }]);
    onChange.mockClear();
    drag(corner, [410, 200], [300, 200]);
    fireEvent.pointerUp(window);
    expect(onChange).not.toHaveBeenCalled();
    expect(document.querySelector("[data-cell=c] .wg-corner")).toBeNull(); // one width only
  });

  it("stops following the pointer when it goes away", () => {
    const onChange = vi.fn();
    const { unmount } = render(<WidgetGrid items={items} onChange={onChange}>{(id, g) => <h2>{g}{id}</h2>}</WidgetGrid>);
    drag(grip("One"), [500, 150]);
    unmount();
    fireEvent.pointerUp(window);
    expect(onChange).not.toHaveBeenCalled();
  });
});
