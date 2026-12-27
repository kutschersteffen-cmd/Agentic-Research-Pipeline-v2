// The handle on a pane's line (spec new-screens, slice 1: AC-1 to AC-3): a drag to the left widens the right panel and marks the grip while it lasts.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PaneGrip } from "../src/components/workbench/PaneGrip";

afterEach(cleanup);

describe("PaneGrip", () => {
  it("marks itself while it is dragged, moves the width by the drag, and keeps the 16 px arrow keys", () => {
    const onChange = vi.fn();
    render(<PaneGrip label="Resize panel" value={300} min={200} max={500} onChange={onChange} />);
    const grip = screen.getByRole("separator", { name: "Resize panel" });
    expect(grip.hasAttribute("data-drag")).toBe(false);
    fireEvent.pointerDown(grip, { clientX: 100, pointerId: 1 });
    expect(grip.hasAttribute("data-drag")).toBe(true);
    fireEvent.pointerMove(grip, { clientX: 60, pointerId: 1 });
    expect(onChange).toHaveBeenLastCalledWith(340);
    fireEvent.pointerUp(grip, { pointerId: 1 });
    expect(grip.hasAttribute("data-drag")).toBe(false);
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    expect(onChange).toHaveBeenLastCalledWith(316);
  });
});
