// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { WidgetGrid, moved } from "../src/components/charts/widget/WidgetGrid";

const WIDGETS = [{ id: "a", title: "First", width: 6 }, { id: "b", title: "Second", width: 3 }, { id: "c", title: "Third", width: 3 }] as const;
const onOrder = vi.fn();

function Grid() {
  const [items, setItems] = useState([...WIDGETS]);
  return (
    <WidgetGrid items={items} onOrder={(ids) => { onOrder(ids); setItems(ids.map((id) => WIDGETS.find((w) => w.id === id)!)); }}>
      {(item, grip) => <section aria-label={item.title}>{grip}</section>}
    </WidgetGrid>
  );
}
const order = () => screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"));
const grip = (title: string) => screen.getByRole("button", { name: `Move ${title}` });

/** jsdom has no layout: the pointer is always over this widget, at this side of it. */
function pointAt(title: string, side: "left" | "right") {
  const cell = screen.getByRole("region", { name: title }).parentElement!;
  cell.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100, bottom: 100, right: 100 }) as DOMRect;
  document.elementFromPoint = () => cell;
  return { clientX: side === "left" ? 10 : 90, clientY: 50, pointerId: 1 };
}
Element.prototype.setPointerCapture = () => {};
Element.prototype.scrollIntoView = () => {};
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("puts a widget before or after another", () => {
  expect(moved(["a", "b", "c"], "c", "a", false)).toEqual(["c", "a", "b"]);
  expect(moved(["a", "b", "c"], "a", "b", true)).toEqual(["b", "a", "c"]);
});

it("moves with the arrow keys, stops at the ends and keeps the focus on the grip", async () => {
  render(<Grid />);
  grip("Third").focus();
  fireEvent.keyDown(grip("Third"), { key: "ArrowLeft" });
  fireEvent.keyDown(grip("Third"), { key: "ArrowUp" });
  expect(order()).toEqual(["Third", "First", "Second"]);
  fireEvent.keyDown(grip("Third"), { key: "ArrowLeft" });
  expect(onOrder).toHaveBeenCalledTimes(2);
  await vi.waitFor(() => expect(document.activeElement).toBe(grip("Third")));
});

it("moves with the pointer to the side it is dropped on", () => {
  render(<Grid />);
  const at = pointAt("Second", "left");
  fireEvent.pointerDown(grip("Third"), at);
  fireEvent.pointerMove(grip("Third"), at);
  fireEvent.pointerUp(grip("Third"), at);
  expect(order()).toEqual(["First", "Third", "Second"]);
});

it("leaves the order alone after Escape, and when dropped beside the grid", () => {
  render(<Grid />);
  const at = pointAt("Second", "right");
  fireEvent.pointerDown(grip("First"), at);
  fireEvent.pointerMove(grip("First"), at);
  fireEvent.keyDown(document.body, { key: "Escape" });
  fireEvent.pointerUp(grip("First"), at);
  document.elementFromPoint = () => document.body;
  fireEvent.pointerDown(grip("First"), at);
  fireEvent.pointerMove(grip("First"), at);
  fireEvent.pointerUp(grip("First"), at);
  expect(onOrder).not.toHaveBeenCalled();
});
