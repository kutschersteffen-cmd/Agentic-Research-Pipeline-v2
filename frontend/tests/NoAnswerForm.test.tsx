// Spec six-severe-ux-findings, slice 4: a save that gets no answer says so, and may be sent again.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { DeskForm, Field } from "../src/features/stewardiq/desk/DeskForm";
import { canLeave, setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { useSend } from "../src/lib/useSend";

type Deferred = { resolve: (v: string) => void; reject: (e: Error) => void };
let sends: Deferred[];
const send = () => new Promise<string>((resolve, reject) => { sends.push({ resolve, reject }); });

function Harness({ button = "Save" }: { button?: string }) {
  const save = useSend({ mutationFn: (call: () => Promise<string>) => call() });
  const [opened, setOpened] = useState(false);
  if (opened) return <p>Guidelines opened</p>;
  return (
    <DeskForm list="#/stewardiq/standards/guidelines" title="Add expectation" save={button} pending={save.isPending} error={save.error} onCancel={() => {}} onSave={() => save.mutate(send, { onSuccess: () => setOpened(true) })}>
      <Field label="Text"><textarea /></Field>
    </DeskForm>
  );
}
/** What the app does after a save: it goes to another address, and the leave guard is asked then, a moment after `onSuccess`. */
let mayLeave: boolean | null;
function Away() {
  const save = useSend({ mutationFn: (call: () => Promise<string>) => call() });
  return (
    <DeskForm list="#/stewardiq/standards/guidelines" title="Add expectation" save="Save" pending={save.isPending} error={save.error} onCancel={() => {}} onSave={() => save.mutate(send, { onSuccess: () => { setTimeout(() => { act(() => { mayLeave = canLeave(); }); }, 0); } })}>
      <Field label="Text"><textarea /></Field>
    </DeskForm>
  );
}
const mountAway = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><Away /></MemoryRouter></QueryClientProvider>);
const mount = (button?: string) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><Harness button={button} /></MemoryRouter></QueryClientProvider>);
const press = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const NOTE = /No answer yet\. It may have been saved\. Your text is still here\./;

beforeEach(() => { sends = []; mayLeave = null; vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }); });
afterEach(() => { cleanup(); setLeaveGuard(null); vi.useRealTimers(); });

describe("a save without an answer", () => {
  it("says so after 30 seconds, with the link, a button that can be pressed again, and the text (AC-40)", async () => {
    mount();
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "We expect a target" } });
    await press("Save");
    await pass(29_000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    await pass(1_000);
    expect(screen.getByRole("alert").textContent).toMatch(NOTE);
    expect(screen.getByRole("alert").textContent).toContain("See the list before you save again.");
    const link = screen.getByRole("link", { name: "See the list" });
    expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual(["#/stewardiq/standards/guidelines", "_blank"]);
    expect((screen.getByRole("button", { name: "Save again" }) as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByLabelText("Text") as HTMLTextAreaElement).value).toBe("We expect a target");
  });

  it("goes on as after any save when the answer comes late (AC-41)", async () => {
    mount();
    await press("Save");
    await pass(35_000);
    await act(async () => { sends[0].resolve("ok"); });
    expect(screen.getByText("Guidelines opened")).toBeTruthy();
  });

  it("sends again with 'Save again', and the answer to that completes the form (AC-42)", async () => {
    mount();
    await press("Save");
    await pass(30_000);
    await press("Save again");
    expect(sends).toHaveLength(2);
    expect(screen.queryByRole("alert")).toBeNull(); // the 30 seconds start anew
    await act(async () => { sends[1].resolve("ok"); });
    expect(screen.getByText("Guidelines opened")).toBeTruthy();
    expect(sends).toHaveLength(2);
  });

  it("completes when the first press is answered and the second never (AC-69)", async () => {
    mount();
    await press("Save");
    await pass(31_000);
    await press("Save again");
    await pass(4_000);
    await act(async () => { sends[0].resolve("ok"); });
    expect(screen.getByText("Guidelines opened")).toBeTruthy();
  });

  it("shows an error only when no press waits any more", async () => {
    mount();
    await press("Save");
    await pass(31_000);
    await press("Save again");
    await act(async () => { sends[1].reject(new Error("422: The text is too short")); });
    expect(screen.queryByText(/too short/)).toBeNull(); // the first press still waits
    await act(async () => { sends[0].reject(new Error("500: No")); });
    expect(screen.getByText(/too short/)).toBeTruthy();
  });

  it("keeps the text of a button that is not 'Save'", async () => {
    mount("Start");
    await press("Start");
    await pass(30_000);
    expect(screen.getByRole("button", { name: "Start" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save again" })).toBeNull();
  });

  it("says nothing after an answer", async () => {
    mount();
    await press("Save");
    await pass(10_000);
    await act(async () => { sends[0].reject(new Error("500: No")); });
    await pass(60_000);
    expect(screen.queryByText(/No answer yet/)).toBeNull();
  });

  it("opens its target without the question when the second press is answered while the first still waits (AC-42)", async () => {
    mountAway();
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "We expect a target" } });
    await press("Save");
    await pass(31_000);
    await press("Save again");
    await act(async () => { sends[1].resolve("ok"); });
    await pass(1);
    expect(mayLeave).toBe(true);
  });

  it("opens its target without the question when the first press is answered at 35 s and the second never (AC-69)", async () => {
    mountAway();
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "We expect a target" } });
    await press("Save");
    await pass(31_000);
    await press("Save again");
    await pass(4_000);
    await act(async () => { sends[0].resolve("ok"); });
    await pass(1);
    expect(mayLeave).toBe(true);
  });

  it("still asks while a save has no answer at all", async () => {
    mountAway();
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "We expect a target" } });
    await press("Save");
    await pass(31_000);
    let ok = true;
    act(() => { ok = canLeave(); });
    expect(ok).toBe(false);
  });
});
