import { useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Menu, MenuItem } from "../src/components/ui/Menu";
import { Modal, Question } from "../src/components/ui/Modal";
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
    render(<><a href="#/x" data-tip="StewardIQ" title="3 waiting for you" aria-label="StewardIQ">icon</a><Tooltips /></>);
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
    render(<><a href="#/x" data-tip="Data Hub" aria-label="Data Hub">icon</a><Tooltips /></>);
    fireEvent.pointerOver(screen.getByRole("link"), { pointerType: "mouse" });
    act(() => void vi.advanceTimersByTime(150));
    expect(screen.getByRole("tooltip").textContent).toBe("Data Hub");
    fireEvent.pointerDown(screen.getByRole("link"));
    expect(screen.getByRole("link").hasAttribute("title")).toBe(false);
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
  it("does nothing while it is disabled", () => {
    const { act_, button } = show(true);
    fireEvent.pointerDown(button, { button: 0 });
    act(() => void vi.advanceTimersByTime(HOLD_MS * 2));
    expect(act_).not.toHaveBeenCalled();
  });
});

it("says how many rows the filters hide, and nothing when they hide none", () => {
  const all = vi.fn();
  const { container, rerender } = render(<HiddenRows hidden={1} unit={["company is", "companies are"]} onShowAll={all} />);
  expect(screen.getByRole("status").textContent).toBe("1 company is hidden by filters.");
  fireEvent.click(screen.getByRole("button", { name: "Show all" }));
  expect(all).toHaveBeenCalledOnce();
  rerender(<HiddenRows hidden={0} unit={["company is", "companies are"]} onShowAll={all} />);
  expect(container.innerHTML).toBe("");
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

it("peeking lasts as long as the button is held", () => {
  const peek = vi.fn();
  const { rerender } = render(<PeekButton peeking={false} onPeek={peek}>Hold for 30 Jun</PeekButton>);
  fireEvent.pointerDown(screen.getByRole("button"));
  expect(peek).toHaveBeenLastCalledWith(true);
  rerender(<PeekButton peeking onPeek={peek}>Hold for 30 Jun</PeekButton>);
  fireEvent.pointerUp(screen.getByRole("button"));
  expect(peek).toHaveBeenLastCalledWith(false);
});
