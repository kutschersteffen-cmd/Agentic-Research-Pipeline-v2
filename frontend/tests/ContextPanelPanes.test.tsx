// Named tabs of the context panel (spec research-workbench, decision 9): `Item`, `Position`, `Draft` … before Source, Checks, Trace and Ask.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, renderHook, screen } from "@testing-library/react";
import { ContextPanel } from "../src/components/ContextPanel";
import { PanelSelectionContext, PanelShowContext, useContextPanel, useOpenedSelection, type ContextPanelState, type PanelSelection } from "../src/lib/contextPanel";

vi.mock("../src/components/AskTab", () => ({ AskTab: () => <p>ask tab</p> }));

const selection = (title: string): PanelSelection => ({
  title,
  panes: [{ id: "item", label: "Item", content: <p>item content</p> }, { id: "position", label: "Position", content: <p>position content</p> }],
  tabs: { source: <p>source content</p> },
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function panelState(over: Partial<ContextPanelState>): ContextPanelState {
  return { docked: true, shown: true, width: 440, chosen: null, selection: selection("Row 1"), show: () => undefined, hide: () => undefined, setSelection: () => undefined, setTab: () => undefined, setWidth: () => undefined, ...over };
}

describe("the context panel's named tabs", () => {
  it("lists them before Source and Ask, opens on the first and shows the chosen one", () => {
    const { rerender } = render(<ContextPanel panel={panelState({})} chat={{} as never} title="Page" />);
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Item", "Position", "Source", "Ask"]);
    expect(screen.getByRole("tab", { name: "Item" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("item content")).toBeTruthy();
    rerender(<ContextPanel panel={panelState({ chosen: "position" })} chat={{} as never} title="Page" />);
    expect(screen.getByText("position content")).toBeTruthy();
    expect(screen.queryByText("item content")).toBeNull();
    rerender(<ContextPanel panel={panelState({ chosen: "source" })} chat={{} as never} title="Page" />);
    expect(screen.getByText("source content")).toBeTruthy();
  });

  it("falls back to the first tab when the chosen one is not on the selection", () => {
    render(<ContextPanel panel={panelState({ chosen: "nothing" })} chat={{} as never} title="Page" />);
    expect(screen.getByRole("tab", { name: "Item" }).getAttribute("aria-selected")).toBe("true");
  });

  it("goes back to the first named tab when the person picks another row", () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: true, media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
    const { result } = renderHook(() => useContextPanel());
    act(() => result.current.setSelection(selection("Row 1")));
    act(() => result.current.setTab("source"));
    expect(result.current.chosen).toBe("source");
    act(() => result.current.setSelection(selection("Row 2")));
    expect(result.current.chosen).toBeNull();
  });
});

describe("a pick with named tabs opens the panel", () => {
  const Page = ({ s }: { s: PanelSelection | null }) => { useOpenedSelection(s); return null; };
  const mount = (show: () => void, s: PanelSelection | null) =>
    render(<PanelShowContext.Provider value={show}><PanelSelectionContext.Provider value={() => undefined}><Page s={s} /></PanelSelectionContext.Provider></PanelShowContext.Provider>);

  it("calls show once per pick, not for a selection without named tabs", () => {
    const show = vi.fn();
    const { rerender } = mount(show, null);
    expect(show).not.toHaveBeenCalled();
    const page = (s: PanelSelection | null) => rerender(<PanelShowContext.Provider value={show}><PanelSelectionContext.Provider value={() => undefined}><Page s={s} /></PanelSelectionContext.Provider></PanelShowContext.Provider>);
    page({ title: "Meeting", tabs: { source: <p>x</p> } });
    expect(show).not.toHaveBeenCalled();
    page(selection("Row 1"));
    expect(show).toHaveBeenCalledTimes(1);
    page({ ...selection("Row 1") }); // same pick, new object
    expect(show).toHaveBeenCalledTimes(1);
    page(selection("Row 2"));
    expect(show).toHaveBeenCalledTimes(2);
  });
});
