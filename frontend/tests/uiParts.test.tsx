import { useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Menu, MenuItem } from "../src/components/ui/Menu";
import { Modal, Question } from "../src/components/ui/Modal";
import { useSheet } from "../src/components/ui/useSheet";
import { Select } from "../src/components/ui/Select";
import { Toast, type Said } from "../src/components/ui/Toast";
import { Tooltips } from "../src/components/ui/Tooltips";
import { HOLD_MS, HoldButton } from "../src/components/ui/HoldButton";
import { HiddenRows } from "../src/components/ui/HiddenRows";
import { changeOf, PartBody } from "../src/components/inbox/PartBody";
import { pickIn } from "./pick";
import { FacetBars } from "../src/components/ui/FacetBars";
import { PeekButton } from "../src/components/ui/PeekButton";

afterEach(cleanup);

describe("Toast", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });
  const wait = (seconds: number) => act(() => { vi.advanceTimersByTime(seconds * 1000); });
  function Host({ first }: { first: Said }) {
    const [said, setSaid] = useState<Said | null>(first);
    return <Toast said={said} onGone={() => setSaid(null)} />;
  }

  it("goes after six seconds, but not while the pointer rests on it (shadcn-look AC-23c)", () => {
    render(<Host first={{ text: "Saved." }} />);
    const toast = screen.getByText("Saved.").parentElement!;
    fireEvent.pointerEnter(toast);
    wait(8);
    expect(screen.queryByText("Saved.")).toBeTruthy();
    fireEvent.pointerLeave(toast);
    wait(7);
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("stays with Undo until it is dismissed, and stays when it is lasting", () => {
    const undo = vi.fn();
    render(<Host first={{ text: "Deleted.", undo }} />);
    wait(60);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Deleted.")).toBeNull();
    expect(undo).not.toHaveBeenCalled();
    cleanup();
    render(<Host first={{ text: "Working.", lasting: true }} />);
    wait(60);
    expect(screen.queryByText("Working.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Working.")).toBeNull();
  });
});

describe("Modal and Question", () => {
  function Page({ ask }: { ask?: () => void }) {
    const [open, setOpen] = useState(false);
    return (
      <>
        <Menu label="More"><MenuItem onClick={() => setOpen(true)}>Rename</MenuItem></Menu>
        {open && <Modal title="Rename policy" onClose={() => setOpen(false)} onAskClose={ask}><input aria-label="Name" autoFocus onKeyDown={(e) => { if (e.key === "Escape" && e.currentTarget.value) e.preventDefault(); }} /></Modal>}
      </>
    );
  }
  const openPage = async () => {
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Rename" }));
    return screen.findByLabelText("Name");
  };

  it("gives the focus back to the button of the menu it was opened from", async () => {
    render(<Page />);
    (await openPage()).focus();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "More" })));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("leaves an Escape to the field that used it, and asks instead of closing where the caller wants that", async () => {
    const ask = vi.fn();
    render(<Page ask={ask} />);
    const name = await openPage();
    fireEvent.change(name, { target: { value: "x" } });
    fireEvent.keyDown(name, { key: "Escape" });
    expect(ask).not.toHaveBeenCalled();
    fireEvent.change(name, { target: { value: "" } });
    fireEvent.keyDown(name, { key: "Escape" });
    expect(ask).toHaveBeenCalledOnce();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("a press beside it closes an open list first, and the window once the list is closed", async () => {
    const close = vi.fn();
    render(<Modal title="Rule" onClose={close}><Select name="Limit" value="a" options={[{ value: "a", label: "Above" }, { value: "b", label: "Below" }]} onChange={() => {}} /></Modal>);
    const pressBeside = () => { for (const press of [fireEvent.pointerDown, fireEvent.mouseDown, fireEvent.mouseUp, fireEvent.click]) press(document.querySelector(".modal-back")!); };
    const list = screen.getByRole("combobox", { name: "Limit" });
    fireEvent.click(list);
    await screen.findByRole("listbox");
    pressBeside();
    expect(close).not.toHaveBeenCalled();
    await waitFor(() => expect(list.getAttribute("aria-expanded")).toBe("false"));
    pressBeside();
    expect(close).toHaveBeenCalledOnce();
  });

  it("a question has no X, ignores a press outside, and takes Escape as no", () => {
    const no = vi.fn();
    render(<Question title="Delete it?" onNo={no} foot={<button type="button">Delete</button>}>Gone for good.</Question>);
    expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
    const back = document.querySelector(".modal-back")!;
    for (const press of [fireEvent.pointerDown, fireEvent.mouseDown, fireEvent.mouseUp, fireEvent.click]) press(back);
    expect(no).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    expect(no).toHaveBeenCalledOnce();
  });
});

describe("Tooltips", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("shows a title after 400 ms with its keys apart, and gives the title back", () => {
    render(<><Tooltips /><button type="button" title="Search or ask (Ctrl K)"><svg /></button><p>Page</p></>);
    const button = screen.getByRole("button");
    fireEvent.pointerOver(button);
    act(() => { vi.advanceTimersByTime(399); });
    expect(screen.queryByRole("tooltip")).toBeNull();
    act(() => { vi.advanceTimersByTime(1); });
    const tip = screen.getByRole("tooltip");
    expect(tip.textContent).toBe("Search or askCtrl K");
    expect(tip.querySelector("kbd")?.textContent).toBe("Ctrl K");
    expect(button.hasAttribute("title")).toBe(false); // else the browser would show its own as well
    expect(button.getAttribute("aria-label")).toBe("Search or ask (Ctrl K)"); // the title was its only name
    fireEvent.pointerOver(screen.getByText("Page"));
    expect(screen.queryByRole("tooltip")).toBeNull();
    expect([button.title, button.hasAttribute("aria-label")]).toEqual(["Search or ask (Ctrl K)", false]);
  });

  it("stays the description of a button with words of its own", () => {
    render(<><Tooltips /><button type="button" title="Takes the newest figures">Update</button><p>Page</p></>);
    const button = screen.getByRole("button", { name: "Update" });
    fireEvent.pointerOver(button);
    act(() => { vi.advanceTimersByTime(400); });
    expect(button.getAttribute("aria-describedby")).toBe(screen.getByRole("tooltip").id);
    fireEvent.pointerOver(screen.getByText("Page"));
    expect([button.title, button.hasAttribute("aria-describedby")]).toEqual(["Takes the newest figures", false]);
  });
});

describe("a name that stands only in a tooltip", () => {
  it("shows with what waits, soon after the mouse comes and at once for the keyboard", () => {
    vi.useFakeTimers();
    render(<><a href="#/x" data-icon-name="StewardIQ" title="3 waiting for you" aria-label="StewardIQ">icon</a><Tooltips /></>);
    const link = screen.getByRole("link");
    fireEvent.pointerOver(link, { pointerType: "mouse" });
    expect(screen.queryByRole("tooltip")).toBeNull();
    act(() => void vi.advanceTimersByTime(150));
    expect(screen.getByRole("tooltip").textContent).toBe("StewardIQ, 3 waiting for you");
    fireEvent.pointerDown(link);
    expect(screen.queryByRole("tooltip")).toBeNull();
    expect(link.getAttribute("title")).toBe("3 waiting for you");
    vi.useRealTimers();
  });
  it("leaves no empty title behind", () => {
    vi.useFakeTimers();
    render(<><a href="#/x" data-icon-name="Data Hub" aria-label="Data Hub">icon</a><Tooltips /></>);
    fireEvent.pointerOver(screen.getByRole("link"), { pointerType: "mouse" });
    act(() => void vi.advanceTimersByTime(150));
    expect(screen.getByRole("tooltip").textContent).toBe("Data Hub");
    fireEvent.pointerDown(screen.getByRole("link"));
    expect(screen.getByRole("link").hasAttribute("title")).toBe(false);
    vi.useRealTimers();
  });
  it("goes when the button is pressed by key, so it does not lie over the list that opens", () => {
    render(<><button type="button" data-icon-name="More">icon</button><Tooltips /></>);
    const button = screen.getByRole("button");
    vi.spyOn(button, "matches").mockReturnValue(true); // jsdom knows no :focus-visible
    act(() => button.focus());
    expect(screen.getByRole("tooltip").textContent).toBe("More");
    fireEvent.keyDown(button, { key: "Enter" });
    expect(screen.queryByRole("tooltip")).toBeNull();
  });
  it.each([
    ["the mark of a chart, which shows its own text", <svg><rect data-testid="other" data-tip="2024" /></svg>],
    ["the name cell of a table", <table><tbody><tr><td data-testid="other" data-name>Nucor</td></tr></tbody></table>],
  ])("leaves %s alone", (_, other) => {
    vi.useFakeTimers();
    render(<>{other}<Tooltips /></>);
    fireEvent.pointerOver(screen.getByTestId("other"), { pointerType: "mouse" });
    act(() => void vi.advanceTimersByTime(1000));
    expect(screen.queryByRole("tooltip")).toBeNull();
    vi.useRealTimers();
  });
});

describe("hold to act", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());
  const show = (disabled = false) => {
    const act_ = vi.fn();
    render(<HoldButton onHold={act_} disabled={disabled}>Release</HoldButton>);
    return { act_, button: screen.getByRole("button", { name: "Hold to release" }) };
  };
  it("acts once it was held long enough, not before", () => {
    const { act_, button } = show();
    fireEvent.pointerDown(button, { button: 0 });
    act(() => void vi.advanceTimersByTime(HOLD_MS - 50));
    fireEvent.pointerUp(button);
    fireEvent.click(button, { detail: 1 });
    act(() => void vi.advanceTimersByTime(HOLD_MS));
    expect(act_).not.toHaveBeenCalled();
    fireEvent.pointerDown(button, { button: 0 });
    act(() => void vi.advanceTimersByTime(HOLD_MS));
    expect(act_).toHaveBeenCalledOnce();
  });
  it("is held with the keyboard as well", () => {
    const { act_, button } = show();
    fireEvent.keyDown(button, { key: "Enter" });
    fireEvent.keyDown(button, { key: "Enter", repeat: true });
    act(() => void vi.advanceTimersByTime(HOLD_MS));
    expect(act_).toHaveBeenCalledOnce();
  });
  it("asks a press that cannot be held for a second one", () => {
    const { act_, button } = show();
    fireEvent.click(button);
    expect(act_).not.toHaveBeenCalled();
    expect(button.textContent).toContain("Press again to confirm");
    fireEvent.click(button);
    expect(act_).toHaveBeenCalledOnce();
  });
  it("stops when the finger leaves the button, which the browser does not say, and when the browser scrolls the page with it", () => {
    const { act_, button } = show();
    button.getBoundingClientRect = () => new DOMRect(100, 100, 150, 32);
    fireEvent.pointerDown(button, { button: 0, pointerType: "touch", clientX: 120, clientY: 110 });
    fireEvent.pointerMove(button, { pointerType: "touch", clientX: 140, clientY: 120 });
    expect(button.dataset.holding).toBe("true");
    fireEvent.pointerMove(button, { pointerType: "touch", clientX: 140, clientY: 60 });
    expect(button.dataset.holding).toBeUndefined();
    fireEvent.pointerDown(button, { button: 0, pointerType: "touch", clientX: 120, clientY: 110 });
    fireEvent.pointerCancel(button);
    act(() => void vi.advanceTimersByTime(HOLD_MS * 2));
    expect(act_).not.toHaveBeenCalled();
    fireEvent.click(button); // no click came from the finger, so this one, later, is a press of its own
    expect(button.textContent).toContain("Press again to confirm");
  });
  it("never acts on short taps, whose click comes after the finger has left", () => {
    const { act_, button } = show();
    for (let tap = 0; tap < 4; tap++) {
      fireEvent.pointerDown(button, { button: 0, pointerType: "touch" });
      act(() => void vi.advanceTimersByTime(60));
      fireEvent.pointerUp(button, { pointerType: "touch" });
      fireEvent.pointerLeave(button, { pointerType: "touch" });
      act(() => void vi.advanceTimersByTime(30));
      fireEvent.click(button);
      expect(button.textContent).toContain("Keep holding");
      act(() => void vi.advanceTimersByTime(100));
    }
    expect(act_).not.toHaveBeenCalled();
  });
  it("asks a hand for nothing more when the button was off while it was let go", () => {
    const { rerender } = render(<HoldButton onHold={() => {}}>Release</HoldButton>);
    const button = screen.getByRole("button");
    button.focus();
    fireEvent.pointerDown(button, { button: 0, pointerType: "mouse", pressure: 0.5 });
    act(() => void vi.advanceTimersByTime(900));
    rerender(<HoldButton onHold={() => {}} disabled>Release</HoldButton>);
    fireEvent.blur(button); // a disabled button loses the focus
    rerender(<HoldButton onHold={() => {}}>Release</HoldButton>); // the server refused
    act(() => void vi.advanceTimersByTime(600));
    fireEvent.pointerUp(document.body);
    fireEvent.click(button);
    expect(button.textContent).toContain("Hold to release");
  });
  it("tells a screen reader what it waits for, also one that sends a pointer before its click", () => {
    vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => { f(0); return 0; });
    const live = document.body.appendChild(Object.assign(document.createElement("div"), { id: "announcer" }));
    const { act_, button } = show();
    fireEvent.keyDown(button, { key: "Enter" });
    fireEvent.keyUp(button, { key: "Enter" });
    expect(live.textContent).toBe("Keep holding: Hold to release");
    act(() => void vi.advanceTimersByTime(1));
    const tap = () => { fireEvent.pointerDown(button, { button: 0, pointerType: "mouse", width: 1, height: 1, pressure: 0 }); fireEvent.pointerUp(button); fireEvent.click(button); };
    tap();
    expect(live.textContent).toBe("Press again to confirm");
    expect(act_).not.toHaveBeenCalled();
    tap();
    expect(act_).toHaveBeenCalledOnce();
    live.remove();
    vi.unstubAllGlobals();
  });
  it("does nothing while it is disabled", () => {
    const { act_, button } = show(true);
    fireEvent.pointerDown(button, { button: 0 });
    act(() => void vi.advanceTimersByTime(HOLD_MS * 2));
    expect(act_).not.toHaveBeenCalled();
  });
});

it("says how many rows the filters hide, and nothing when they hide none", () => {
  const all = vi.fn();
  const lines = (hidden: number) => <main id="main" tabIndex={-1}><HiddenRows hidden={hidden} unit={["company is", "companies are"]} onShowAll={all} /></main>;
  const { rerender } = render(lines(1));
  expect(screen.getByRole("status").textContent).toBe("1 company is hidden by filters.");
  fireEvent.click(screen.getByRole("button", { name: "Show all" }));
  expect(all).toHaveBeenCalledOnce();
  expect(document.activeElement).toBe(screen.getByRole("main")); // the button goes, the keyboard stays on the page
  rerender(lines(0));
  expect(screen.getByRole("main").innerHTML).toBe("");
});

describe("the old and the new value of a part", () => {
  const fact = (label: string, value: string) => ({ label, value });
  it("are found by the names the server gives them", () => {
    expect(changeOf([fact("Company", "Acme"), fact("Value now", "10"), fact("New value", "12")])).toEqual({ before: fact("Value now", "10"), now: fact("New value", "12"), rest: [fact("Company", "Acme")] });
    expect(changeOf([fact("Value", "12")])).toBeNull();
  });
  it("stand side by side, the other facts below", () => {
    render(<PartBody part={{ title: "Acme", href: "", facts: [fact("Company", "Acme"), fact("Value before", "985 kt"), fact("Value", "912 kt")] }} fromReport={false} />);
    expect(document.querySelector("del")!.textContent).toBe("985 kt");
    expect(document.querySelector("ins")!.textContent).toBe("912 kt");
    expect([...document.querySelectorAll(".ibx-facts dt")].map((d) => d.textContent)).toEqual(["Company"]);
  });
});

it("a line of the report that is a code reads as words, or is left out (spec nine-medium-ux-findings AC-65, AC-66)", () => {
  const sections = [{ title: "From the report", lines: ["object:pay_component:base-salary", "object:pay_component:r10", "Total: net of hedges"] }];
  render(<PartBody part={{ title: "Acme", href: "", sections }} fromReport={false} />);
  expect([...document.querySelectorAll("p")].map((p) => p.textContent)).toEqual(["Base salary", "Total: net of hedges"]);
});

it("a value in a row is changed there", async () => {
  const change = vi.fn();
  render(<Select quiet name="Lead" value="Ana" options={[{ value: "Ana", label: "Ana" }, { value: "Ben", label: "Ben" }]} onChange={change} />);
  await pickIn(screen.getByRole("combobox", { name: "Lead" }), "Ben");
  expect(change).toHaveBeenCalledWith("Ben");
});

it("the bars show counts, filter, and take the filter back", () => {
  const change = vi.fn();
  const rows = ["A", "B", "C", "D", "E", "F"].map((value, i) => ({ value, count: 60 - i * 10 }));
  const { rerender } = render(<FacetBars label="Sector" rows={rows} value="" onChange={change} />);
  expect(screen.queryByRole("button", { name: /^F/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^B/ }));
  expect(change).toHaveBeenLastCalledWith("B");
  rerender(<FacetBars label="Sector" rows={rows} value="F" onChange={change} />);
  const chosen = screen.getByRole("button", { name: /^F/ }); // the chosen one stays in sight
  expect(chosen.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(chosen);
  expect(change).toHaveBeenLastCalledWith("");
});

it("bars show the values that have rows when the usual first ones have none", () => {
  render(<FacetBars label="Sector" value="" onChange={() => {}} rows={["A", "B", "C", "D", "E", "F", "G"].map((value) => ({ value, count: value === "G" ? 1 : 0 }))} />);
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["A0", "B0", "C0", "D0", "G1", "Show all 7"]);
});

it("peeking lasts as long as the button is held", () => {
  const peek = vi.fn();
  const { rerender } = render(<PeekButton peeking={false} onPeek={peek}>Hold for 30 Jun</PeekButton>);
  fireEvent.pointerDown(screen.getByRole("button"));
  expect(peek).toHaveBeenLastCalledWith(true);
  rerender(<PeekButton peeking onPeek={peek}>Hold for 30 Jun</PeekButton>);
  fireEvent.pointerUp(screen.getByRole("button"));
  expect(peek).toHaveBeenLastCalledWith(false);
});

it("a list from the lower edge follows the finger on its handle, and closes when pulled far enough", () => {
  const close = vi.fn();
  const Sheet = () => <div className="ui-sheet" data-testid="sheet"><span data-testid="grab" {...useSheet(close).grab} /></div>;
  render(<Sheet />);
  const [sheet, grab] = [screen.getByTestId("sheet"), screen.getByTestId("grab")];
  fireEvent.pointerMove(grab, { clientY: 50 }); // not held yet
  expect(sheet.style.getPropertyValue("translate")).toBe("");
  const pull = (to: number) => {
    fireEvent.pointerDown(grab, { clientY: 10, pointerId: 1 });
    fireEvent.pointerMove(grab, { clientY: to });
    const moved = sheet.style.getPropertyValue("translate");
    fireEvent.pointerUp(grab, { clientY: to });
    return moved;
  };
  expect(pull(40)).toBe("0px 30px");
  expect(sheet.style.getPropertyValue("translate")).toBe("");
  expect(close).not.toHaveBeenCalled();
  pull(100);
  expect(close).toHaveBeenCalledOnce();
});

it("a tap beside a list on a phone closes it with its click, and presses nothing behind it", async () => {
  const behind = vi.fn();
  render(<div onClick={behind}><label>Sort by<Select value="a" options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} onChange={() => {}} /></label></div>);
  const field = screen.getByRole("combobox", { name: "Sort by" });
  fireEvent.click(field);
  await screen.findByRole("listbox");
  behind.mockClear();
  const shade = document.querySelector(".ui-shade")!;
  fireEvent.pointerDown(shade);
  fireEvent.mouseDown(shade);
  expect(field.getAttribute("aria-expanded")).toBe("true"); // still there, or the click would go to the page
  fireEvent.click(shade);
  await waitFor(() => expect(field.getAttribute("aria-expanded")).toBe("false"));
  expect(behind).not.toHaveBeenCalled();
});
