// The shared list-and-source layout (Argus results/detail, PR 3).
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { SourceSplit, useSourcePanel } from "../src/components/SourceSplit";
import type { ActiveSource } from "../src/components/SourcePanel";

const SRC: ActiveSource = { title: "ar.pdf — p. 3", src: "", quote: "the quote" };
afterEach(cleanup);

describe("SourceSplit", () => {
  it("shows the list alone until a source is open, then the panel beside it", () => {
    const { rerender } = render(<SourceSplit source={null} onClose={() => undefined} className="extra"><p>list</p></SourceSplit>);
    expect(document.querySelector(".split-review.extra .split-review-main")?.textContent).toBe("list");
    expect(document.querySelector(".source-panel")).toBeNull();
    rerender(<SourceSplit source={SRC} onClose={() => undefined}><p>list</p></SourceSplit>);
    expect(screen.getByRole("heading", { name: "ar.pdf — p. 3" })).toBeTruthy();
  });

  it("can keep a hint panel in place while nothing is open", () => {
    render(<SourceSplit source={null} onClose={() => undefined} showEmpty><p>list</p></SourceSplit>);
    expect(document.querySelector(".source-panel-empty")).not.toBeNull();
  });

  it("closes with Escape, but not while typing in a field", () => {
    const onClose = vi.fn();
    render(<SourceSplit source={SRC} onClose={onClose}><input aria-label="note" /></SourceSplit>);
    fireEvent.keyDown(screen.getByLabelText("note"), { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(document, { key: "x" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not listen for Escape with no source open", () => {
    const onClose = vi.fn();
    render(<SourceSplit source={null} onClose={onClose}><p>list</p></SourceSplit>);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("useSourcePanel", () => {
  it("opens a source and closes it again", () => {
    const { result } = renderHook(() => useSourcePanel());
    expect(result.current.source).toBeNull();
    act(() => result.current.open(SRC));
    expect(result.current.source?.title).toBe("ar.pdf — p. 3");
    act(() => result.current.close());
    expect(result.current.source).toBeNull();
  });
});
