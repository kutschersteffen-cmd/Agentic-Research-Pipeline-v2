// Named tabs of the context panel (spec research-workbench, decision 9): `Item`, `Position`, `Draft` … before Source, Checks, Trace and Ask.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { ContextPanel } from "../src/components/ContextPanel";
import { PanelShowContext, PanelShownContext, useContextPanel, useRowPick, type ContextPanelState, type PanelSelection } from "../src/lib/contextPanel";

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

  it("without Ask (Argus) it shows only the selection's tabs until Ask is asked for, and with nothing picked says what to do", () => {
    const { rerender } = render(<ContextPanel panel={panelState({})} chat={{} as never} title="Page" ask={false} />);
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Item", "Position", "Source"]);
    rerender(<ContextPanel panel={panelState({ chosen: "ask" })} chat={{} as never} title="Page" ask={false} />);
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Item", "Position", "Source", "Ask"]);
    expect(screen.getByText("ask tab")).toBeTruthy();
    rerender(<ContextPanel panel={panelState({ chosen: "item" })} chat={{} as never} title="Page" ask={false} />);
    expect(screen.getByText("item content")).toBeTruthy();
    rerender(<ContextPanel panel={panelState({ selection: null })} chat={{} as never} title="Page" ask={false} />);
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
    expect(screen.getByText("Pick something on the page to see its details here.")).toBeTruthy();
  });

  it("puts actions that decide on the content below its frame, and in the head on Ask", () => {
    const deciding = { ...selection("Row 1"), actions: <button type="button">Approve</button>, actionsAtFoot: true };
    const { container, rerender } = render(<ContextPanel panel={panelState({ selection: deciding, chosen: "source" })} chat={{} as never} title="Page" />);
    const frame = container.querySelector(".ctx-unit")!;
    expect(frame.textContent).toContain("source content");
    expect(frame.textContent).not.toContain("Approve");
    expect(frame.nextElementSibling!.className).toBe("ctx-foot");
    expect(frame.nextElementSibling!.textContent).toBe("Approve");
    expect(container.querySelector(".ctx-head")!.textContent).not.toContain("Approve");
    rerender(<ContextPanel panel={panelState({ selection: deciding, chosen: "ask" })} chat={{} as never} title="Page" />);
    expect(container.querySelector(":is(.ctx-unit, .ctx-foot)")).toBeNull();
    expect(container.querySelector(".ctx-head")!.textContent).toContain("Approve");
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

  it("opens a new selection on the pane it names, not on the first", () => { // AC-91: "Open in the filing" on a closed panel
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: true, media: q, addEventListener: () => undefined, removeEventListener: () => undefined }));
    const { result } = renderHook(() => useContextPanel());
    act(() => result.current.setSelection({ ...selection("Row 1"), opensOn: "position" }));
    expect(result.current.chosen).toBe("position");
    act(() => result.current.setSelection(selection("Row 1")));
    expect(result.current.chosen).toBeNull();
  });
});

describe("a row pick opens the panel", () => {
  const Row = ({ on, select, clear }: { on: boolean; select: () => void; clear: () => void }) => {
    const pick = useRowPick();
    return <button type="button" onClick={() => pick(on, select, clear)}>row</button>;
  };
  const mount = (show: () => void, shown: boolean, on: boolean) => {
    const select = vi.fn();
    const clear = vi.fn();
    render(<PanelShowContext.Provider value={show}><PanelShownContext.Provider value={shown}><Row on={on} select={select} clear={clear} /></PanelShownContext.Provider></PanelShowContext.Provider>);
    fireEvent.click(screen.getByText("row"));
    return { select, clear };
  };

  it("selects the row and opens the panel", () => {
    const show = vi.fn();
    const { select, clear } = mount(show, false, false);
    expect(select).toHaveBeenCalledTimes(1);
    expect(clear).not.toHaveBeenCalled();
    expect(show).toHaveBeenCalledTimes(1);
  });

  it("clears the picked row when the panel is open", () => {
    const show = vi.fn();
    const { select, clear } = mount(show, true, true);
    expect(clear).toHaveBeenCalledTimes(1);
    expect(select).not.toHaveBeenCalled();
    expect(show).not.toHaveBeenCalled();
  });

  it("opens the panel again on the picked row after it was closed with ×", () => {
    const show = vi.fn();
    const { select, clear } = mount(show, false, true);
    expect(select).toHaveBeenCalledTimes(1);
    expect(clear).not.toHaveBeenCalled();
    expect(show).toHaveBeenCalledTimes(1);
  });
});
