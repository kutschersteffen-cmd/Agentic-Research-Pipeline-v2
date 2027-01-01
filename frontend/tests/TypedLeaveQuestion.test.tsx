// Spec six-severe-ux-findings, slice 3: a form asks before typed text is lost.
import { useEffect, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { DeskForm, Field } from "../src/features/stewardiq/desk/DeskForm";
import { DayField } from "../src/components/DayField";
import { canLeave, setLeaveGuard } from "../src/lib/leaveGuard";

afterEach(() => { cleanup(); setLeaveGuard(null); });

type Demo = { onSave?: () => void; onCancel?: () => void; error?: unknown; start?: string; pending?: boolean; refused?: boolean };
/** `start`: text that the app puts in after the form opened, as the draft of a letter. */
function Demo({ onSave = () => {}, onCancel = () => {}, error = null, start = "", pending = false, refused }: Demo) {
  const [text, setText] = useState("");
  useEffect(() => setText(start), [start]);
  return (
    <MemoryRouter>
      <DeskForm title="Add expectation" save="Save" pending={pending} error={error} refused={refused} onSave={onSave} onCancel={onCancel}>
        <Field label="Text"><textarea value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <Field label="Kind"><select defaultValue="a"><option value="a">A</option><option value="b">B</option></select></Field>
        <Field label="Day"><DayField /></Field>
      </DeskForm>
    </MemoryRouter>
  );
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const leave = (queryOnly = false) => { let ok = true; act(() => { ok = canLeave(queryOnly); }); return ok; };

describe("a form of the desk", () => {
  it("lets the person go while nothing is typed", () => {
    render(<Demo />);
    expect(leave()).toBe(true);
  });

  it("asks once a text field differs, and keeps the text on Keep editing", () => {
    render(<Demo />);
    type("Text", "A goal");
    expect(leave()).toBe(false);
    expect(screen.getByRole("heading", { name: "Discard your changes?" })).toBeTruthy();
    expect(screen.getByText("What you changed here is lost.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByText("Discard your changes?")).toBeNull();
    expect((screen.getByLabelText("Text") as HTMLTextAreaElement).value).toBe("A goal");
  });

  it("does not ask when the text is back as it opened", () => {
    render(<Demo />);
    type("Text", "A goal");
    type("Text", "");
    expect(leave()).toBe(true);
  });

  it("does not count a choice or a date", () => {
    render(<Demo />);
    type("Kind", "b");
    type("Day", "2026-05-01");
    expect(leave()).toBe(true);
  });

  it("does not count text that the app put in", () => {
    render(<Demo start="Dear Sir" />);
    expect((screen.getByLabelText("Text") as HTMLTextAreaElement).value).toBe("Dear Sir");
    expect(leave()).toBe(true);
    type("Text", "Dear Madam");
    expect(leave()).toBe(false);
  });

  it("does not ask after Cancel", () => {
    const onCancel = vi.fn();
    render(<Demo onCancel={onCancel} />);
    type("Text", "A goal");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
    expect(leave()).toBe(true);
  });

  it("does not ask after a save that was answered, and asks again for more text", () => {
    const onSave = vi.fn();
    const { rerender } = render(<Demo onSave={onSave} />);
    type("Text", "A goal");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalled();
    expect(leave()).toBe(false); // nothing was answered yet
    rerender(<Demo onSave={onSave} pending />);
    rerender(<Demo onSave={onSave} />);
    expect(leave()).toBe(true);
    type("Text", "A goal, more");
    expect(leave()).toBe(false);
  });

  it("asks again when the save was refused, also when the page shows the refusal itself", () => {
    const { rerender } = render(<Demo />);
    type("Text", "A goal");
    rerender(<Demo pending />);
    rerender(<Demo error={new Error("No")} />);
    expect(leave()).toBe(false);
    rerender(<Demo pending />);
    rerender(<Demo refused />);
    expect(leave()).toBe(false);
  });

  it("asks when a press sent nothing", () => {
    const { rerender } = render(<Demo />);
    type("Text", "A goal");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    rerender(<Demo />);
    expect(leave()).toBe(false);
  });

  it("lets the move that comes with the answer go without a question", () => {
    let moved: boolean | null = null;
    function Page() {
      const [saved, setSaved] = useState(false);
      useEffect(() => { if (saved) moved = canLeave(); }, [saved]); // the app checks the guard in an effect of its own, after the form's
      return <><Demo pending={!saved} onSave={() => {}} /><button type="button" onClick={() => setSaved(true)}>Answer</button></>;
    }
    render(<Page />);
    type("Text", "A goal");
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    expect(moved).toBe(true);
  });

  it("leaves a move that changes only the query alone", () => {
    render(<Demo />);
    type("Text", "A goal");
    expect(leave(true)).toBe(true); // a plain form is not reset by another query
  });
});
